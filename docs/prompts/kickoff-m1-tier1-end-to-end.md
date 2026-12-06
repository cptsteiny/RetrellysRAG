# Kickoff: milestone M1 (Tier 1 end to end), built in phases

Use this prompt to start a new session. M0 (Foundation) is complete (commit 3eee113,
reconciled 2026-11-29). M1 is planned in seven phases
(`docs/plans/2026-11-29-m1-phases.md`). The owner approved the phase map and the phase 1
plan on 2026-11-29 (stop 1). **A session started from this prompt implements the current
phase**, unless the owner says it is a planning session for the next phase (step 5 of
"Implement the phase"). M1 is the first usable release: a person or agent adds documents and gets
attributed, verified evidence back, with the safety, approval and recovery machinery in
place (spec 16 section 4). It holds 1,009 requirement IDs.

**Session setting.** An implementation session runs the coordinator on Opus at medium
effort; a planning session on Opus at high effort (owner, 2026-11-30).

## How sessions follow each other (owner, 2026-11-29)

Planning and implementation are separate sessions (CLAUDE.md rule 2; the `start-milestone`
skill; decision log, working agreements).

| Session | Does | Ends by |
|---|---|---|
| Planning | Writes a phase plan, its plan review and fixes, and the spec clarifications it names with their review; the owner (P1) or the coordinator (P2 onward) approves it | Updating this prompt for that phase, and stopping. It starts no implementation |
| Implementation | Builds the current phase from its approved plan, wave by wave, with reviews | Closing the phase (section "Close the phase") and updating this prompt |

The next phase's plan may be drafted and reviewed while the current phase is built (decision
log, working agreements, 2026-11-29); its implementation starts in a new session after this
prompt is updated for it.

## Authority (from the owner, 2026-11-29)

The owner authorises the following without asking again:

- Every task, wave, review and fix of an approved phase plan, including dispatching
  sub-agents, committing locally and pushing to the private remote `origin`.
- Writing the plans of phases 2 to 7 and approving each once the `plan-reviewer` finds no
  must-fix issue and it stays inside the approved specs and decisions; tell the owner, who
  can stop it.
- Deviations from a plan that are logical, low in risk and in the spirit of M1's goals and
  requirements: reordering, splitting or merging tasks; changing a test's design while it
  still verifies its requirement; adding helper code a task needs; fixing a defect found
  along the way; moving a task to another wave or phase when a dependency demands it.
  Record each deviation in the task report and the state table.
- Spec clarifications that describe behaviour chosen while building, without changing a
  decision: write them (spec writer), check them (spec reviewer), record them, and tell the
  owner in the next progress report.
- Placing deferred work in a later milestone with its own requirement ID.

Come to the owner only for these:

1. **Ask first** (CLAUDE.md rule 8 and the decisions): any model or dataset download,
   including the floor embedder; running benchmarks (the `[CAL]` figures of STO-340,
   RDM-114); installing anything outside the project's uv environment, including the plugin
   into a host on the owner's machine; making the repository public (D-047) and the release
   build (SEC-306); manual runs on the owner's machines or a rented cloud machine (RDM-110,
   spec 02 open point 10). State the time and disk needed each time.
2. **Decisions.** Anything that conflicts with or changes an entry of
   `docs/decisions/decision-log.md` (use the `change-decision` skill), a licence outside
   SEC-301's allow-list, and a blocker or a finding that risks data loss or safety
   (CLAUDE.md rule 11).
3. **A material departure** from an approved plan: dropping or postponing a requirement the
   plan delivers, changing a public interface other phases rely on, or a change of scope.
4. **Truly blocked.** Always raise it, with what you tried, the options, and your
   recommendation.

## Start here

1. Read `CLAUDE.md`, `docs/README.md`, `docs/specs/README.md`, the whole of
   `docs/decisions/decision-log.md` (D-001 to D-110 and the working agreements; the next
   entry is D-111), `docs/plans/m0-lessons.md`, `.claude/rules/testing.md`,
   `.claude/rules/python.md` and the `start-milestone` skill (sections 5 and 6 drive this
   session).
2. Read the phase map `docs/plans/2026-11-29-m1-phases.md` (section 1 rules for every
   phase; sections 5 and 5.1 list clauses a phase must test) and the whole P1 plan
   `docs/plans/2026-11-29-m1-p1-storage-core.md` (global constraints, choices, interfaces,
   waves, file ownership, error boundaries, review units, the tasks).
3. Read the reviews behind it: `docs/plans/reviews/m1-p1-plan-review.md`,
   `m1-p1-plan-review-2.md` and `m1-p1-spec-clarifications-review.md`.
4. Run `git status`, `git log --oneline -15`, `uv --version`, `uv run pytest -q` (about
   three minutes; 1,138 tests pass at the pause) and
   `uv run python tools/trace_check.py --milestone M1 --phase P1 --phase-map docs/plans/2026-11-29-m1-phases.md --report-only`
   (87 of P1's 90 IDs untested at the pause).
5. Read the state tables at the end of this file. If the row "Planning remainder" is not
   done, finish it first (next section); it is planning, and the session that finishes it
   ends by updating this prompt (the rule above). Otherwise tell the owner in a few lines
   what this session will build, and start the first wave that is not done.

## Planning remainder before wave 1

**Done 2026-11-30.** Both steps are complete; this section is kept as a record. A new
session skips it and starts wave 1.

The session that wrote this prompt paused while two planning steps of P1 were still open.
Both are planning, not implementation.

1. **Re-review Task 1's spec fixes.** The spec review of Task 1
   (`docs/plans/reviews/m1-p1-spec-clarifications-review.md`, SR-1 to SR-30) found 10
   must-fix issues. Every finding was applied: specs 01, 02 and 04 by the spec writer, specs
   03, 11, 13, 15 and 16 by the coordinator (the commit after 17b7796 in `git log`).
   Dispatch the `spec-reviewer` (Opus, high) on the change since commit 7c54e30 to specs 01,
   02, 03, 04, 11, 13, 15 and 16, checking that each SR finding is resolved and nothing new
   conflicts. The reviewer writes no file: record its findings and your audit in a
   "Re-review" section of that review file, fix every must-fix finding, run
   `uv run python tools/spec_check.py` and `uv run pytest tests/docs tests/tools`, and commit
   `M1 P1 task 1: spec clarifications reviewed`.
2. **Align the P1 plan with the reviewed specs.** The SR findings changed what some tasks
   must build. Dispatch one `general-purpose` agent (Opus, high) to edit only the P1 plan,
   then check it mechanically (90 map rows equal the P1 IDs; each test named inside its own
   task; no wave holds two tasks changing one file). Record the change in the plan's status
   row as a deviation agreed under the authority above, and tell the owner.

   | Finding | Tasks |
   |---|---|
   | SR-1 (append writes every non-orphan row above `high_water`; acquire step 6 appends the delta) | 18, 21 |
   | SR-2 (which file operations need `worker.lock`) | 18, 21 |
   | SR-3 (`covered_upto` is the end of the processed id range; consecutive ranges) | 21 |
   | SR-4 (dual writes inside `KeywordIndex.add` and `remove`, whoever calls them) | 16, 19 |
   | SR-5 (`trigram_search` refuses a substring with no 3-character literal run; keeps only chunks with a `chunk_fts` row) | 16 |
   | SR-7 (`release_originals` per version; the next expiry pass releases an expired version still `stored`) | 20, 22 |
   | SR-8 (the late `holds_os_lock = 1` write is conditional) | 8 |
   | SR-10 (a version-0 query log gets every script) | 11 |
   | SR-11, SR-12 (registry repositories declare the version they need; "before any read") | 4 |
   | SR-14, SR-15 (the progress row's keys; the enqueue at acquire; units only while `index.lexical` is on; the notice `STO_KEYWORD_REBUILDING`) | 16, 21 |
   | SR-16, SR-24 (`artifact_seq` allocation; `input_fingerprint` full 64 hex, pairs sorted by `input_id` then `input_hash`) | 4, 15 |
   | SR-17 (fence read; `recover_moved` checks the fence first; a per-corpus purge mutex) | 22 |
   | SR-19 (every space operation raises the epoch with reason `space`) | 17, 18 |
   | SR-20, SR-21 (`collect_orphans` is a job under the lease; `collect_tmp` skips `*.vec.*.tmp`) | 21 |
   | SR-22 (M1 parts of STO-061, STO-143, STO-195, STO-197, STO-198, STO-230, STO-252, STO-253, STO-279, STO-281: each has a named test) | carry-forward table; 4, 8, 18, 21, 22 |
   | SR-23 (every path that frees `worker.lock` takes the file-write lock first, STO-288's included) | 8, 18 |
   | SR-26 (`recover_moved` and `sweep_leftovers` in the protocols) | 5 |
   | SR-28 (`check_corpus` reports stale ids as awaiting `worker.lock`) | 21 |

When both are done, update this prompt's state and stop the session: P1's implementation
starts in a new session (the rule above).

## Implement the phase

1. **Waves.** Follow the plan's wave table. Dispatch each task to an `implementer` agent
   with the plan file and the task number, at most four in flight, with the model and effort
   you judge right (the plan's table is a suggestion; set both on the dispatch); small tasks
   you may do yourself. Each implementer writes its report to
   `docs/plans/reports/m1-p1-task-NN.md` and does not commit.
2. **After each wave**, run `uv run pytest`, `uv run --isolated --python 3.12 pytest`,
   `uv run ruff check` and `uv run ruff format --check` yourself, then commit each task's
   files with its own message (`M1 P1 task <N>: <name>`). Push after each wave and watch CI
   on the three systems (`gh run watch <id> --exit-status` in the background).
3. **Review each unit** with the `code-reviewer` before connected work starts (the plan's
   Review units table names each unit, its focus, a suggested model and what waits for it). Write
   the review to `docs/plans/reviews/m1-p1-r<N>-<slug>.md`.
4. **Audit every finding** (skill section 5): fix now (directly, or by an implementer whose
   fix is re-reviewed), defer to the end of the phase, place in a later milestone with its
   own requirement, or stop and ask the owner. Record the outcome in the review file and in
   the state tables below.
5. **The next phase is planned in its own session**, not this one (owner, 2026-11-30:
   planning runs on Opus at high effort, implementation at medium). When P1 reaches wave 5,
   tell the owner that P2's planning session can start. That session reads this prompt,
   follows the "Planning" row of the table above and the phase map's section 3, and touches
   only `docs/plans/`, the specs its clarifications name, and this prompt's P2 rows; it
   commits a spec edit before telling this session, so the mapping tests stay green. It may
   run while P1 is still being built (decision log, working agreements, 2026-11-29).

## Close the phase

Run the P1 plan's completion checks, including the phase trace (`untested: 0`), the
requirement map check, and the tests the phase map's sections 5 and 5.1 give P1. Every
deferred finding is fixed or placed. CI is green on all jobs. Update the plan's status, the
phase map's P1 row and this prompt (set the next phase as current), commit, push, and tell
the owner. The next phase starts in a new session.

When P7 is done, run M1's completion checks (RDM-100 rule, RDM-110 to RDM-114), record M1
complete in spec 16 and write M1's lessons file.

## Sub-agents: model and effort

At most four in flight, where dependencies allow. Every agent writes its output to a file in
the repository and returns a short summary. You choose each agent's type, model and effort
by your own judgement of the work, quality first and then cost, and set the model and effort
explicitly on every dispatch (CLAUDE.md, sub-agents). Opus, Sonnet or Haiku; Fable only when
you run on Fable. The table and the plan's model table are starting points, and departing
from them needs no record. When a finding about concurrency, crash safety, data loss or
security is not clear-cut to audit at this session's effort, have a high-effort agent check
it before you decide.

| Work | Agent | Suggested model and effort |
|---|---|---|
| Audits, merging, small tasks | you | |
| A task of the plan | `implementer` | The plan's model table (Opus high for storage, concurrency, crash safety, security and public interfaces; extra-high for lease, fence and recovery; Sonnet for contained work) |
| Unit review | `code-reviewer` | The plan's review-units table |
| Plan of the next phase: task detail of a section | `general-purpose` | Opus, high |
| Plan review | `plan-reviewer` | Opus, high |
| Spec change or clarification | `spec-writer`, then `spec-reviewer` | Opus, high |
| Licence and release-history checks of a new dependency | `researcher` | Sonnet, high (web only) |

## Rules that bite hardest

- Decisions are binding (rule 1). Spec, then plan, then code, with implementation in its own
  session (rule 2).
- Test first, traced to the spec (rule 3); the report quotes the red run; a test of M0 code
  is shown to fail on the old code in a scratch worktree, never with `git stash`.
- Every new dependency: licence checked (rule 5), a register entry with its release history
  read before it is added (`register_check.py` fails otherwise). A lock change moves the
  cutoff and the refresh date together (`supply-chain/README.md`); the first-party wheel
  needs `uv lock --project plugin/runtime --refresh-package retrellysrag` after a rebuild.
- Tests never download a model or call a paid API; use fakes behind the protocols.
- Shared working tree: never `git stash`, `git checkout -- <path>`, `git reset` or
  `git clean`; tasks in a wave touch disjoint files.
- No personal names, email addresses or local user paths in committed files (rule 10).
- Spec 16 holds no dates (RDM-004), and every map row marked `parts` is listed in its open
  points (RDM-003).

## Session limits and stalls

- When a usage limit stops work, the next session reads the state tables below, runs
  `git status`, and re-dispatches the stopped task from its report and the files on disk
  (agents of an earlier session cannot be resumed from a new one; within one session, resume
  a stopped agent with SendMessage).
- An agent can wait on a permission prompt that only the owner can answer. Tell the owner at
  once which agent is waiting.
- Never claim an agent's result before its notification arrives.

## Progress reports

After each wave and at each phase's end, update the state tables below and commit them. Tell
the owner briefly: what landed, review outcomes, deviations taken, plans approved under the
working agreement, and anything that needs them.

## State

| Step | Status |
|---|---|
| M0 complete and reconciled | done, 2026-11-29 (3eee113; reconciliation commits after it) |
| Stage A: phase map and P1 plan | done, 2026-11-29: phase map (seven phases, every M1 ID placed once), P1 plan (25 tasks, 90 IDs), two plan reviews fixed; owner approved at stop 1 with D-107 (`numpy`), D-108 (`lxml`), D-109 (`input_fingerprint` bytes) (c5e581b) |
| Planning remainder (Task 1 re-review; plan aligned with the reviewed specs) | done, 2026-11-30: re-review fixed (RR-1 to RR-19), plan aligned (Task 22 to wave 4, Task 11 to wave 5, review unit R11 added); P1 implementation starts in a new session |
| P1 Storage and records | **complete locally, 2026-12-05** (`docs/plans/2026-11-29-m1-p1-storage-core.md`; 91 requirements with STO-347, added by D-110): every task and review closed (R12 last), completion checks 1 to 6 pass on macOS; check 7 (CI green on Windows, macOS, Linux) waits for the owner's CI go-ahead; nothing pushed since the CI pause |
| **Current phase** | **P2 Ingestion**: plan not started (planning session next; first settle the CI strategy with the owner) |
| P3 Corpora, configuration and models | not started |
| P4 Retrieval and query | not started |
| P5 Operations and evaluation | not started |
| P6 Interfaces | not started |
| P7 Release and exit (ask-first items) | not started |
| M1 complete | not started |

### P1 tasks

Wave 0 was started in the planning session, before the owner set the separate-sessions
rule; it is done apart from Task 1's re-review.

| Task | Wave | Status |
|---|---|---|
| 1 Spec clarifications | 0 | done: re-review fixed and committed (`M1 P1 task 1: spec clarifications reviewed`) |
| 2 Phase-map and trace tooling | 0 | done, ae740e7 (report `docs/plans/reports/m1-p1-task-02.md`) |
| 3 `numpy` | 0 | done, 7b6f4f0; CI green on all jobs (report `m1-p1-task-03.md`) |
| 4 Schema, visible set, private directories, read path | 1 | done, c6c32a1 (report `m1-p1-task-04.md`); deviation: two M0 tests (`test_registry`, `test_copy`) brought to the M1 schema by the coordinator |
| 5 Record types, protocols, P1 keys | 1 | done, 1a73a9e (report `m1-p1-task-05.md`); deviation: M0 key tests and RDM-101's planted keys updated for the M1 keys (planted keys now M2 or later) |
| 7 STO-341 reopen after a crash | 1 | done, 52abf5e (report `m1-p1-task-07.md`). For Task 10: the worker detects `STO_DB_BUSY` with `detail.reason = open_failed` and calls `requeue_after_open_failure` at its next open. For Task 11: every open, the query log's included, now retries up to 5 s on an I/O error |
| 9 STO-344 relative data home | 1 | done, 6d4bbd8 (report `m1-p1-task-09.md`); deviation: CFG-903's test uses absolute temporary paths (Windows) |
| 13 Document records | 2 | done, a3269c2 (report `m1-p1-task-13.md`) |
| 14 Texts, chunks, placements, tables | 2 | done, 366823f (report `m1-p1-task-14.md`) |
| 15 Derived artifacts | 2 | done, db9c92c (report `m1-p1-task-15.md`). For Task 20: `set_status` refuses `valid` on null text; a tombstoned artifact returns only through `rewrite` (R3-F1) |
| 16 Keyword index | 2 | done, 1f7a808 (report `m1-p1-task-16.md`; Opus high) |
| 6 Corpus configuration layer | 3 | done, 31eccb1 (report `m1-p1-task-06.md`) |
| 8 STO-342 lease after a stalled holder; OS-lock retry | 3 | done, 0ae1020 (report `m1-p1-task-08.md`; Opus extra-high) |
| 12 STO-032 pending-approval rules | 3 | done, 5c2f7ab (report `m1-p1-task-12.md`) |
| 17 Embeddings in SQLite | 3 | done, 1accdfa (report `m1-p1-task-17.md`). For Task 18: delete the `PENDING_METHODS` entry in `tests/storage/test_protocols.py` |
| 10 STO-345 guard; busy requeue; WAL checkpoint | 4 | committed a210bc3; R7 closed |
| 18 Vector files and exact search | 4 | committed f5e3f0e; R8 closed |
| 19 `index_changes` | 4 | committed 516de73; R9 closed |
| 22 Originals purge, release, `moved_pending` | 4 | committed d8976a7, FB-9 da36a3c; R11 closed (moved from wave 5, 2026-11-30) |
| 11 STO-346 query-log open without waiting | 5 | committed d5bba20; R7 with 10 (moved from wave 4, 2026-11-30) |
| 20 Document commit and propagation | 5 | committed 1de0d8e; R9 closed; FB-13a 2494c8b, 74108f1 |
| 23 Epoch noticing and relocation | 5 | committed 0f5fe75; R10 closed |
| 24 Disk usage and counts | 5 | committed 1244562; R10 closed |
| 21 Rebuilds, orphan collection, lease-start checks | 6 | committed 9979eb0 (its worker.py changes landed as a patch after FB-10); R10 closed 055fffe |
| 25 Phase completion | 7 | done locally 2026-12-05: checks 1 to 6 pass on macOS (Python 3.13 and 3.12, 1778 passed each); check 7 (CI on three systems) waits for the owner's CI go-ahead |

### Reviews

| Unit | Reviewer | Outcome |
|---|---|---|
| Plan review of the phase map and P1 plan | `plan-reviewer`, Opus high | 9 must-fix, 15 should-fix, 3 notes; all fixed but PR-25 (deferred) (`docs/plans/reviews/m1-p1-plan-review.md`) |
| Re-review of the plan fixes | `plan-reviewer`, Opus high | 1 must-fix, 9 should-fix, 4 notes; all fixed (`m1-p1-plan-review-2.md`) |
| Spec review of Task 1 | `spec-reviewer`, Opus high | 10 must-fix, 16 should-fix, 4 notes; all applied (`m1-p1-spec-clarifications-review.md`) |
| Re-review of Task 1's spec fixes | `spec-reviewer`, Opus high | SR-1 to SR-30 resolved; 1 must-fix, 11 should-fix, 7 notes; all applied (same file, "Re-review") |
| R1 Schema and interfaces (4, 5) | Opus high | 0 must-fix, 3 should-fix, 6 notes; F1 and F2 in fix batch FB-1, F3 fixed (9fda99e), F4/F8/F9 passed to tasks, F5/F6/F7 deferred (`m1-p1-r1-schema-interfaces.md`, Audit) |
| R2 Open and path follow-ups (7, 9) | Opus high | 1 must-fix, 2 should-fix, 3 notes; F1, F3 and F2's budget parameter in FB-1 (running), F2's query-log part to Task 11, F5 deferred (`m1-p1-r2-open-path.md`, Audit) |
| R3 Records and corpus layer (13, 14, 15, 6) | Opus high | 0 must-fix, 3 should-fix, 4 notes; F1 to F3 and F7 in fix batch FB-2 (running), F4 and F6 to the end-of-phase spec clarification, F5 to P3 (`m1-p1-r3-records-corpus-layer.md`, Audit) |
| R4 Keyword index (16) | Opus high | 0 must-fix, 6 should-fix, 5 notes; fix batch FB-4 running; F7 to the end-of-phase spec clarification, F8 to Task 21 (`m1-p1-r4-keyword-index.md`, Audit) |
| R5 Lease and approvals (8, 12) | Opus high | 0 must-fix, 4 should-fix, 4 notes; F1 to F5 in fix batch FB-6 (running), F6 and F8 to Task 18, F7 to the end-of-phase spec clarification (`m1-p1-r5-lease-approvals.md`, Audit) |
| R6 Embeddings (17) | Opus high | 0 must-fix, 2 should-fix, 3 notes; all five in fix batch FB-3 (running) (`m1-p1-r6-embeddings.md`, Audit) |
| R7 Guard and query log (10, 11) | Opus high | closed 2026-12-04 (FB-10 8ea5506, b735214, 8819d22, fourth follow-up); owner question at end of P1: R7-F2 with RF10c-F1 (round-robin claim, schema change); RF10c-N3 to the spec clarification |
| R8 Vector files (18) | Opus high | closed 2026-12-04 (FB-11 6612171; RF11-N2 fixed with the macOS CI fix; RF11-N1, N3 deferred to end of P1) |
| R9 Indexing and propagation (19, 20) | Opus high | closed 2026-12-04 (FB-12 ed49a75; RF12-N1 to N3 to FB-13) |
| R10 Rebuilds, noticing, usage (21, 23, 24) | Opus high | FB-14 committed 61aab92 (F1, N1 to N4, N6; N5 in the spec clarification); re-review done, **closed** 055fffe. RF14-N1 (`previous_path` repair only under the failing generation) to P5 with OPS-161/162; the `test_checks_wait_for_the_os_lock` failure was a test race (B wrote before its corpus fence was raised), test fixed |
| R11 Originals purge and release (22), before 20 and 21 | Opus high | closed (FB-9 da36a3c) |
| R12 Busy cap (STO-347, D-110) | Opus high | 0 must-fix, 1 should-fix, 2 notes; all three fixed test first (R12 fix commit); **closed**. R12-F3b (a cancel at a non-busy requeue writes an empty report, pre-existing) deferred to the end of M1 (`m1-p1-r12-busy-cap.md`, Audit) |

### Deferred findings

| Finding | Outcome |
|---|---|
| PR-25: spec 16 RDM-102 names "the M0 parts of PLG-912", whose row is not marked `parts` | Deferred to the next spec 16 change; no effect on M1 |
| CI red since fadc349: the reviewed spec 02 added `STO_KEYWORD_REBUILDING` and reworded the `STO_DB_BUSY` hint, but the catalogue lagged (STO-287 test) | Fixed, 42b8f47 (brings forward Task 16's `codes.py` line) |
| R1-F5: DAT-165 and the trigger freeze `input_fingerprint` for an artifact regenerated in place (M6) | Settled in FB-13a: no trigger change (DAT-165 as written keeps it fixed); whether a rewrite refreshes it is spec 04 open point 12 (M5/M6); a later migration can recreate the trigger |
| R1-F6: a registry in a read-only directory fails at start with a raw error (M0 behaviour; choice 4's directory clause) | Fixed, FB-13b 9bf1e07 (`STO_DB_READONLY` naming the directory) |
| R1-F4 (part): harden `derived_artifacts_fixed` and `origin_records_keep` against `INSERT OR REPLACE` | Fixed, FB-13a 2494c8b (insert triggers) and 74108f1 (`UPDATE OR REPLACE` onto a kept origin record, FB13a-N2) |
| R1-F7, R2-F5: spec 02 section 18 (no `KeywordIndex.rebuild`, `compact` is `rebuild(compact=True)`) and STO-164 (open-failure requeue) wording | End-of-P1 spec clarification |
| FB-13a: spec 02 section 18 should list `KeywordIndex.has_rows` and `VectorIndex.live_ids` | Done, b6c79ec |
| FB-13a found: `valid_context_prefix` took the newest prefix; TIR-027 says earliest `generated_at`, then lowest `artifact_id` | Fixed directly by the coordinator (test first), 74108f1 |
| R1-F8: batch and size keys accept 0 | Tasks 18 and 21 clamp to at least 1 (tell them at dispatch) |
| R2-F2: the query-log open's budget 0 on the query path | Task 11 (tell it at dispatch); FB-1 adds the parameter |
| FB-1 (R1-F1, R1-F2, R2-F1 to R2-F4) | Fixed, 5771dfb; re-review: 1 must-fix (FB1-F1: `readonly_shm=1` can make a concurrent writer's `-shm` read-only), 2 notes; fix batch FB-5 drops `readonly_shm`. Spec 02 section 14 clarification (end of phase): a report-only read may create or change `-shm`, never the database or `-wal` |
| R3-F4, R3-F6: spec 01 `line_count`; CFG-122 and CFG-251 order of the fixed-key check | End-of-P1 spec clarification |
| R3-F5: a derived change of `index.lexical` (through `tiers.tier`) must also discard a keyword rebuild | P3 planning (tier and switch keys) |
| Task 6 open point: P6's tools pass their snapshot to the write-time cross-key check (CFG-103) | P6 (FB-2 adds the argument) |
| R4-F7: what `trigram_search` returns while a keyword rebuild is pending (spec 02 open point 18) | End-of-P1 spec clarification |
| R4-F8: `create_rebuild_tables` and the `keyword_rebuild` row take one trigram value | Task 21 (tell it at dispatch) |
| Task 8 deviation 1: `LeaseLost` from an `on_os_lock` or `on_acquire` hook at a step-3 acquire propagates; M0's worker loop catches only `RagError` | Task 21 (worker hook registration; tell it at dispatch); R5 to judge |
| Task 8 deviations 2, 8, 9: Task 18 tests `os_lock_held` (plus STO-198's renewal check) for its own writes and never calls `release()` while holding its file-write lock | Task 18 (tell it at dispatch) |
| FB-3 points: spec 02 section 5 lists the index `embeddings_live`; TIR-063 narrowed (a chunk whose new vector is refused is not dense-findable until re-embedded) | End-of-P1 spec clarification |
| FB-2 (R3-F1 to F3, F7), FB-3, FB-4 | Fixed, fffed32, 83aa997, 04ac51f; re-review (2026-12-02) closed all 19 findings, R6 closed. Two should-fix: FB2-F1 (`unset` skips CFG-103) and FB4-F1 (damaged FTS5 index reported as a malformed expression), fix batch FB-7 running; Task 19 waits for it |
| FB2-F3: fallback for a held key with no order can be stricter than both layers | P3 (per-key order) |
| FB3-F1: a later migration that rebuilds `embeddings` must recreate `embeddings_live` | Any later migration of `embeddings` |
| FB3-F2: the embed job raises the `embeddings` epoch when the returned ids or `rejected` are non-empty | P3 embed job |
| FB4-F2: round-trip test of every `keyword_rebuild` row written | Task 21 (tell it at dispatch) |
| FB-7 (FB2-F1, FB4-F1) | Fixed, 84d888d; re-review: FB4-F1 closed; FB7-R3-1 (`unset`, like `set`, fails open without a full snapshot) and FB7-R3-3 (untested skip) | End of P1: fix batch FB-8 rebuilds the corpus layer from stored rows in the transaction |
| FB7-R3-2: `layer_values` blocks removing a row | P3 (first key with `layer_values`) |
| FB7-R4-2: hint on a raw keyword database error | P4 planning (keyword leg) |
| R11 (Task 22): F1 untested guards, F2 raw busy error, F3 superseded put-back, N2, N3 | Fix batch FB-9 running; short re-review, then Task 20 |
| R11-N4: `check_corpus` reports malformed `purge-*` files; R11-N1 relies on Task 21's `purge-` skip | Task 21 (tell it at dispatch) |
| Task 19 report: a chunk whose index text changes (prefix, reprocessed `index_header`) keeps its old vector and is not listed as wanting one (spec 04 section 2.4 calls it stale) | Task 20 brief and R9 to judge; P3 embed job detects stale vectors; where staleness is detected goes to the end-of-P1 spec clarification |
| FB-5 and FB-6 re-review: no must-fix or should-fix; R2 and R5 closed. FB5-N1 (empty `-wal` left on a clean writer close race) | End-of-P1 spec clarification and docstring |
| FB6-N1: one try at freeing `worker.lock` on a found loss; a server-side holder would keep it until it touches the corpus again | P6 server holder task (tell it at dispatch) |
| CI 47041552283: `test_yield_makes_holder_release_and_stay_away__STO_191` (M0) failed on macOS 3.13: the test timed the stay-away from the challenger's stop, the code times it from the yield | Fixed in the test (bound from the last sight of the first holder); a stay-away mutant still fails it |
| R7 (Tasks 10, 11): F1 partial FTS5 report, F2 busy requeue spin, F3 dead-letter subject, N1, N2 | FB-10 committed 8ea5506; re-review: RF10-F1 (must-fix regression: `_step` never returns with several slow busy jobs), RF10-F2, RF10-N1; second follow-up done (hold = one tick plus the job's run time, accepted; three or more slow busy jobs on one corpus can still wait: known limit); CI 47283858974 red on Windows 3.13 in two FB-10 busy tests, routed to the same agent; then a short re-review closes R7 |
| R7-F2 (part): should a job that is busy forever ever end (STO-055 retry class has no cap) | **Settled** 2026-12-05 by the owner: D-110, STO-347 (busy cap `data.worker.max_busy_s`), committed bffdc5b; RF10c-F1 (round-robin claim) stays a known limit |
| R12-F3b: a `cancel` that wins at a preemption, stop, yield or release requeue writes an empty run report (MST-093; pre-existing) | End of M1: pass the worker's report through those requeues, test first |
| R7-N3: cost of re-preparing statements after the authorizer re-install | P8 performance |
| FB-9 (da36a3c) re-review: R11 closed. FB9-F1 (no test for "re-read and move in one transaction"; probe saved) | End-of-P1 fix batch with FB-8 |
| FB9-N1: `collect_orphans` test covers an object put back with no row | Task 21 (tell it at dispatch) |
| FB9-N3: `add_version` can insert `stored` without the file check | Task 20 (told at dispatch); R9 checks |
| R8 (Task 18): F1 (must-fix, Windows test order), F2 to F6 | FB-11 committed 6612171; CI 47283858974 red on macOS (3.12, 3.13): `test_resumed_lock_owner_append_leaves_file_correct__STO_343__STO_195` probe never takes worker.lock; fixed in the test (probe and B raced for the lock; not caused by FB-11; failure now dumps A's stacks), committed with RF11-N2 (m1-p1-fb-11-ci.md); R10 also reviews this fix |
| R8-F7: float16 scores are the dot product with the stored value, not exact cosine (2 % of top-10 orders differ on near-ties) | Owner, 2026-12-03: code stays; end-of-P1 spec clarification rewords STO-100 and STO-121 (dot product with float32(stored), equal to cosine up to float16 rounding) |
| R9 (Tasks 19, 20): F3, F4, F6, F8 | FB-12 committed ed49a75; R9 closed; RF12-N1 to N3 to FB-13 |
| R9-F1, F2, F7: header and prefix staleness (`changed`, `reembed`), index access through protocols | End of P1: spec clarification first, then fix batch FB-13. P2 planning assumes the commit detects a changed header (owner told 2026-12-03) |
| R9-F5: closure over dependents of a replaced artifact | Open point placed in M5/M6 at the spec clarification |
| R9-F9: the expiry pass visits unchanged sources too | P2 planning |
| RF11-N1 (torn append with zero rows passes the lease-start check), RF11-N3 (spec 02 omits FB-11's additions) | FB-13 and the end-of-P1 spec clarification |
| Task 23 open point: a read-only `registry.db` open leaves read-only `-wal`/`-shm` files, so later registry writes fail with "readonly database" (M0 code) | End-of-P1 `STO_DB_READONLY` fix |
| Task 23 open point: P4's result cache drops on `on_relocated` as well as `on_change` (first sight at the new path calls no `on_change`) | P4 planning |
| Task 23 open point: an idle store on another thread holds the old directory open on Windows after relocation | R10 to judge |
| CI flakes seen once each (2026-12-04): `test_cpu_heavy_limit_across_corpora__STO_163` (run 47353999293, timing margin 8.1 s against 4 s) and `test_three_process_race__STO_193` (run 47352929143); CI at b735214 green on all six legs | Fixed in the tests (FB-13b, 2314499): STO-163 counts from the slot seen free (Windows frees a killed process's lock late); STO-193 races with `lapse_s = 60`. Windows proof waits for CI |
| End-of-P1 spec clarification (2026-12-04) | Running: spec 02 (Opus), spec 04 (Opus), specs 01 and 12 (Sonnet); change lists in docs/plans/reports/m1-p1-spec-clarification-*.md; then spec-reviewer, the spec 16 rows, and FB-13 |
| CI paused (owner, 2026-12-04): GitHub Actions minutes ran out; commit locally, no pushes or CI until the owner says go; CI strategy settled after P1 | Local runs on macOS only until then; Windows and Linux branches unproven |
| Spec clarification 01/12 (2026-12-04): new DAT-104 (`line_count` rule; `ChunkRepo` already refuses a mismatch) | DAT-104 placed in P2 with DAT-100 to DAT-103 (extracted text); FB-13: a test named DAT-104 for the repository check; fix the fixture at `tests/storage/test_schema.py:243` (`count("\n") + 1`); P2 computes `line_count` with `line_count_of` |
| Spec clarification 12: `check_corpus_write` makes no class or scope checks of CFG-251 step 4 | P6 planning: the `config` tool adds them where they apply |
| Spec 04 open point 13 (2026-12-04): jobs are enqueued after the commit (ING-251), so a crash between commit and enqueue loses the re-embed list of kept chunks whose index text changed; nothing finds them again | P2 planning (the commit and its enqueue); FB-13 states the gap in code comments only |
| Spec 04 clarification: TIR-125 (a prefix turning valid or not valid passes its chunk in `changed`), M4 | Already in spec 16's M4 range TIR-110 to 139; M4 planning |
| Spec fix S9: `check_corpus_write` parses the value (step 5) before checking allowed layers (step 4); CFG-251 now requires layers first | FB-13: check layers before parsing, with a test |
| Spec fix M4: after a prefix acceptance the owning `prefix` job's follow-on unit (lease holder) rewrites the keyword row; two valid prefixes: index text uses the earlier `generated_at`; spec 04 open point 14 (re-claim after acceptance) | M4 planning |
| STO_DB_READONLY fix (2026-12-04): coordinator accepts `read_txn` leaving READONLY raw (a write in a read transaction is a caller bug, STO-051), chmod healing of read-only `-wal`/`-shm` in `connect`, and the message wording | Done with the fix (m1-p1-sto-db-readonly.md) |
| STO_DB_READONLY: callers passing no path (`originals`, `maintenance`, `copy`, `migrate`) name "a database file"; `migrate._script_error` maps read-only to `STO_MIGRATION_FAILED` | FB-13: pass the path; map read-only in migrate to `STO_DB_READONLY` |
| End-of-P1 spec clarification | Committed e4ed4db with the STO_DB_READONLY fix (reviewed twice) |
| FB-13 (end-of-P1 fix batch), split | FB-13a 2494c8b (R9-F1/F2/F7, RF12-N1 to N3, DAT-104 test, open point 13 comments, R1-F4, R1-F5); re-review: FB13a-N1 (lexical-off keyword row) and N2 (UPDATE OR REPLACE) fixed 74108f1; dense-off header change added to spec 04 open point 13 (P2). FB-13b 9bf1e07 (FB-8 + FB9-F1, CFG-251 order, RF11-N1, R1-F6, STO_DB_READONLY paths, CI flakes STO-163 and STO-193); re-review (`m1-p1-r3-records-corpus-layer.md`): FB13b-F2 (regression: read-only script refusal escaped the read path as `STO_DB_READONLY`), F3 (STO-163 bound too loose) and F1 (`set` vs stored ignored rows) fixed 2314499. All closed |
| FB-14 notes | P5: a retried relocation passes `previous_path`, and works after a release and re-take (RF14-N1); P6: the server follows a relocation like the worker; STO-282 could say orphan collection creates and removes `tmp/purge-*` files (wording, next spec pass) |
| FB-12: the history-off job clears only versions superseded at or before its `created_at`; P6 enqueues it when history is turned off (every off switch enqueues a new job), same UTC clock; a commit reads `ctx.now` and `history_searchable` together | P6 planning |
| CI 47142512846 red on Windows (3.12, 3.13): Task 18's never-run Windows branch of `test_stalled_rebuild_writes_nothing_after_losing_the_lock__STO_343__STO_113` (A's `.tmp` removed while A is alive) | R8 diagnoses; fix in the R8 fix batch |
| FB-5 open part: `SQLITE_READONLY` on a corpus write has no catalogue code | End-of-P1 spec clarification adds `STO_DB_READONLY` (not retryable) to spec 02 section 16, then a small fix maps the family in `translate`; spec 02 section 14 text: a report-only read may change only `-shm` (drop FB-1's `readonly_shm` proposal) |
| R5-F6, R5-F8: Task 18's file-write lock must not deadlock when a `before_lock_release` hook runs on a writer thread; `vector_file_checks` tests `os_lock_held` | Task 18 (tell it at dispatch); R8 checks |
| R5-F7: STO-342 wording (a clean release older than `lapse_s`) | End-of-P1 spec clarification |
| In flight (2026-12-02): Task 19, Task 11 (wave 5; brief: budget 0, R2-F2), re-review of FB-5 (f975009) and FB-6 (92edc67), R11 on Task 22 (d8976a7). Committed: FB-7 84d888d, FB-5 f975009, FB-6 92edc67, Task 22 d8976a7 | After the FB-5 re-review: close R2, then Task 10. After the FB-6 re-review: Task 18 (brief: R5-F6, R5-F8, R1-F8, Task 8 deviations 2, 8, 9; delete `PENDING_METHODS`). After R11: Task 20 (brief: R3-F1) once 19 is in. P2 planning may start (wave 5 reached, owner told 2026-12-02) |
