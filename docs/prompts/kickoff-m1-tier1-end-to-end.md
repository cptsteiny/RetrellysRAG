# Kickoff: milestone M1 (Tier 1 end to end), planned and built in phases

Use this prompt to start a new session. M0 (Foundation) is complete (commit 3eee113,
reconciled 2026-11-29). This session, and the ones after it, plan M1 in phases and
implement them. M1 is the first usable release: a person or agent adds documents and
gets attributed, verified evidence back, with the safety, approval and recovery
machinery in place (spec 16 section 4). It holds 1,009 requirement IDs, 993 not yet
covered by a test; M0 held 222.

## Authority (from the owner, 2026-11-29)

The owner authorises the following without asking again:

- Every step of this kickoff, in the order it gives.
- Writing the M1 phase map and every phase plan, and the coordinator's approval of
  the plans for phases 2 onward once the `plan-reviewer` finds no must-fix issue
  (decision log, working agreements, 2026-11-29). The phase map and the phase 1
  plan are the exception: the owner approves them (stop 1 below).
- Every task, wave, review and fix of an approved phase plan, including dispatching
  sub-agents, committing locally and pushing to the private remote `origin`.
- Deviations from a plan that are logical, low in risk and in the spirit of M1's
  goals and requirements: reordering, splitting or merging tasks; changing a test's
  design while it still verifies its requirement; adding helper code a task needs;
  fixing a defect found along the way; moving a task to another wave or phase when a
  dependency demands it. Record each deviation in the task report and the state
  table.
- Spec clarifications that describe behaviour chosen while building, without
  changing a decision: write them (spec writer), check them (spec reviewer), record
  them, and tell the owner in the next progress report.
- Placing deferred work in a later milestone with its own requirement ID.

Come to the owner only for these:

1. **Planned stop.** The phase map and the phase 1 plan, for approval (owner's
   choice, 2026-11-29). Present them with a short summary and the plan review.
2. **Ask first** (CLAUDE.md rule 8 and the decisions): any model or dataset
   download, including the floor embedder; running benchmarks (the `[CAL]` figures
   of STO-340, RDM-114); installing anything outside the project's uv environment;
   making the repository public (D-047) and the release build (SEC-306); manual
   runs on the owner's machines or a rented cloud machine (RDM-110, spec 02 open
   point 10). State the time and disk needed each time.
3. **Decisions.** Anything that conflicts with or changes an entry of
   `docs/decisions/decision-log.md` (use the `change-decision` skill), a licence
   outside SEC-301's allow-list (the first one is known: `lxml`, below), and a
   blocker or a finding that risks data loss or safety (CLAUDE.md rule 11).
4. **A material departure** from an approved plan: dropping or postponing a
   requirement the plan delivers, changing a public interface other phases rely
   on, or a change of scope.
5. **Truly blocked.** Always raise it, with what you tried, the options, and your
   recommendation for the way forward.

## Start here

1. Read `CLAUDE.md`, `docs/README.md`, `docs/specs/README.md` (all 17 files
   approved), the whole of `docs/decisions/decision-log.md` (D-001 to D-106 and the
   working agreements; the next entry is D-107), `docs/plans/m0-lessons.md`,
   `.claude/rules/testing.md` and the `start-milestone` skill (section 3 has the
   phased-plan rules).
2. Run `git status`, `git log --oneline -15`, `uv --version` and
   `uv run pytest -q` (about three minutes; 1,127 tests pass at the start).
3. Read spec 16 section 4 (M1) and run
   `uv run python tools/trace_check.py --milestone M1 --report-only` for the list
   of IDs. Read `docs/plans/2026-11-20-m0-foundation.md` for the shape of a plan
   (requirement map, tasks, review units) and `docs/plans/reviews/m0-audit.md`.
4. Note the 2026-11-29 reconciliation: specs 00, 02, 11, 12 and 16 gained
   clarifications describing what M0 built, three M1 requirements (STO-344 to
   STO-346), and decisions D-104 to D-106 (chunk occurrence numbers; what a held
   key keeps). The record is `docs/plans/reviews/m0-spec02-reconciliation-changes.md`
   and `docs/plans/m0-lessons.md`.
5. Tell the owner in a few lines what this session will produce, then begin
   stage A.

## What M1 delivers

Spec 16 section 4 lists it by spec. In short: the data model of chunks, origins,
originals, versions, dates, propagation and citations (spec 01); the keyword index,
embeddings and vector files, table cells and the M0 follow-ups STO-341 to STO-346
(spec 02); the nine-step ingestion pipeline with every base format, code grammars,
secret scan, metadata and chunking (spec 03); the retriever interface, T0 `scan`,
`lexical`, `dense`, `hybrid` with `rrf`, and the embed job (spec 04); query stages at
T0 and T1, fusion, packaging, paging, cache and explain (spec 05); corpus lifecycle,
subscriptions, project file, profiles and access (spec 07); the embedding provider,
catalogue, hardware detection, download approval and fingerprints (spec 09); the
server, 13 query tools and the M1 admin tools, plugin, hook, skills, commands and
the corpus and project configuration layers (specs 10 to 12); jobs, consent,
approvals, audit, `status`, `doctor`, export, import, snapshots, purge and upgrades
(spec 13); the query log, feedback, metrics and golden runs (spec 14); and the M1
security controls (spec 15). Exit criteria: RDM-110 to RDM-114.

## Stage A: phase map and phase 1 plan (ends at stop 1)

1. **Phase map** `docs/plans/<date>-m1-phases.md`. Give every M1 ID to exactly one
   phase, in dependency order, with each phase's goal, entry conditions, exit
   checks and the phases it may overlap with. A starting proposal, to refine
   against the specs:

   | Phase | Content | Depends on |
   |---|---|---|
   | P1 Data and storage core | Spec 01 records and identifiers; spec 02 keyword index, embeddings and vector files, table cells, golden and eval tables, `pending_approvals` rules, `disk_usage`; STO-341 to STO-346; M1 parts of DAT-003 and STO-255 | M0 |
   | P2 Ingestion | Spec 03 pipeline, sync and dry run, roots, formats, code grammars, metadata, chunking, hand-off; spec 15 secret scan and parser hardening | P1 |
   | P3 Models, retrieval and query | Spec 09 embedding provider, catalogue, hardware detection, download approval, fingerprints; spec 04 retrievers and embed job; spec 05 stages, fusion, packaging, paging, cache, explain | P1; tests use fixture data, so it can overlap P2 |
   | P4 Corpora, configuration and operations | Spec 07; spec 12 corpus and project layers and `config`; spec 13 jobs, consent, approvals, audit, `status`, `doctor`, export, import, snapshots, purge, upgrades; spec 15 permissions, credentials, egress, export gate | P1; parts can overlap P2 and P3 |
   | P5 Interfaces and evaluation | Spec 10 server, tools, elicitation, resources; spec 11 plugin, hook, skills, commands, `retrellys worker`; spec 14 query log, feedback, metrics, golden runs; spec 15 envelope and injection check | P2 to P4 |
   | P6 Release and exit | RDM-110 to RDM-114, the `[CAL]` benchmarks, first-start measurement, public repository and release build (all ask first) | P5 |

   Refined in stage A to seven phases (`docs/plans/2026-11-29-m1-phases.md`): P1 Storage
   and records; P2 Ingestion; P3 Corpora, configuration and models; P4 Retrieval and query;
   P5 Operations and evaluation; P6 Interfaces; P7 Release and exit. The phase map is the
   reference from here on.

2. **Phase 1 plan** `docs/plans/<date>-m1-p1-<slug>.md`, following the
   `start-milestone` skill section 3: requirement map, tasks in waves of at most four
   with disjoint files, the suggested model and effort per task, tests first,
   error-boundary tables, new dependencies with licence and register entry, review
   units with their focus, carry-forward items from `docs/plans/m0-lessons.md`
   section 2 that belong to P1, and the phase's completion checks.
3. **Drafting in parallel.** Write the phase map and the plan's skeleton yourself
   (interfaces, waves, review units). Then up to three `general-purpose` agents on
   Opus at high effort may each write the task detail of disjoint sections, from a
   brief that names the section, the IDs, the interfaces it must use and the plan
   template; you merge and make the whole consistent.
4. Dispatch the `plan-reviewer` (Opus, high) on the phase map and the P1 plan. Fix
   every must-fix finding and record the review.
5. **Stop 1.** Bring the owner the phase map and P1 plan with a summary, the
   review outcome, and the open owner questions below. Wait for approval.

## Stage B onward: build each phase

For each phase, in order:

1. **Implement in waves.** Dispatch the wave's tasks to `implementer` agents, at
   most four in flight, using the plan's model and effort. Small tasks you may do
   yourself. After each wave, run `uv run pytest`, `uv run ruff check` and
   `uv run ruff format --check` yourself, then commit each task's files with its own
   message (`M1 P<K> task <N>: <name>`). Push after each wave; watch CI on the three
   systems.
2. **Review each unit** with the `code-reviewer` before connected work continues
   (skill section 5): Opus at high effort for concurrency, crash safety, security
   and public interfaces; Sonnet at high effort for simpler units; a short re-review
   for a fix. Independent units may be reviewed while unconnected waves proceed.
3. **Audit every finding** and pick one outcome: fix now (directly, or by an
   implementer whose fix is re-reviewed), defer to the end of the phase or milestone,
   place in a later milestone with its own requirement, or stop and ask the owner.
4. **Plan the next phase** while the current phase's last waves and reviews run:
   write the plan, run the `plan-reviewer`, fix must-fix findings, approve it under
   the working agreement and tell the owner in the progress report.
5. **Close the phase**: every phase requirement has a passing test (trace check on
   the phase's IDs), deferred findings are fixed or placed, CI is green, and the
   state table and the phase plan's status are updated.

When P7 is done, run M1's completion checks (RDM-100 rule, RDM-110 to RDM-114),
record M1 complete in spec 16 and write M1's lessons file.

## Sub-agents: model and effort

At most four in flight, where dependencies allow. Every agent writes its output to a
file in the repository and returns a short summary.

| Work | Agent | Model and effort |
|---|---|---|
| Phase map, plan skeleton, merging, audits | you | |
| Task detail of a plan section | `general-purpose` | Opus, high |
| Plan review | `plan-reviewer` | Opus, high |
| Storage, migrations, jobs, lease, recovery, concurrency | `implementer` | Opus, high (extra-high for lease, fence and recovery) |
| Security boundaries: egress, permissions, credentials, approvals, secret scan, parser hardening, export gate | `implementer` | Opus, high |
| Format parsers, chunking, retrievers, query stages, tool and CLI wrappers with clear specs | `implementer` | Sonnet, high |
| Fixtures, catalogue tables, register entries, documentation | `implementer` | Sonnet, medium (Haiku for purely mechanical edits) |
| Unit review | `code-reviewer` | Opus, high (concurrency, safety, security, public interfaces); Sonnet, high (simpler) |
| Licence and release-history checks of a new dependency | `researcher` | Sonnet, high (web only) |
| Spec change or clarification | `spec-writer`, then `spec-reviewer` | Opus, high |

Prefer Sonnet where it is enough: the M0 sessions hit the weekly usage limit.

## Open owner questions to bring at stop 1

- **`lxml`.** Its own licence is BSD-3-Clause, but its binary wheels bundle libiconv
  under LGPL-2.1 (`docs/research/supply-chain/2026-11-register-release-history.md`,
  register entry `lxml`). If a P1 or P2 parser needs it (DOCX and PPTX libraries
  usually do), bring the options: accept with a recorded note, make the formats that
  need it an optional extra, or use parsers without it. Research which platforms'
  wheels contain libiconv first (`researcher`, web only).
- Any other new dependency whose licence or bundled code falls outside SEC-301.

## Rules that bite hardest

- Decisions are binding (rule 1). Spec, then plan, then code (rule 2): no task
  starts before its phase plan is approved.
- Test first, traced to the spec (rule 3); the report quotes the red run.
- Every new dependency: licence checked (rule 5), a register entry with its release
  history read before it is added (`register_check.py` fails otherwise).
- Tests never download a model or call a paid API; use fakes behind the protocols.
- Shared working tree: never `git stash`, `git checkout -- <path>`, `git reset` or
  `git clean`; tasks in a wave touch disjoint files.
- No personal names, email addresses or local user paths in committed files
  (rule 10); this includes third-party maintainers' names in research notes.

## Session limits and stalls

- When a session or usage limit stops work, the next session reads this file's
  state table, runs `git status`, and resumes each stopped agent with SendMessage
  (its work so far is saved) instead of starting a new one.
- An agent can wait on a permission prompt that only the owner can answer. When
  that happens, tell the owner at once which agent is waiting.
- Never claim an agent's result before its notification arrives.

## Progress reports

After each wave and at each phase's end, update the state table below and commit
it. Tell the owner briefly: what landed, review outcomes, deviations taken, plans
approved under the working agreement, and anything that needs them.

## State

| Step | Status |
|---|---|
| M0 complete and reconciled | done, 2026-11-29 (3eee113; reconciliation commits after it) |
| SEC-302 register reviewed and enforced | done, 2026-11-29 (70183bb) |
| Research for stop 1: `numpy` register review, `lxml` libiconv per platform | done, 2026-11-29 (`docs/research/supply-chain/2026-11-numpy-register.md`, `2026-11-lxml-libiconv.md`) |
| M1 phase map | drafted and reviewed, 2026-11-29: seven phases, every M1 ID placed once; MOD-075 moved to P2 and the audit writer to P3 by the plan review (`docs/plans/2026-11-29-m1-phases.md`) |
| P1 plan | merged, reviewed twice and fixed, 2026-11-29: review 1 (9 must-fix, 15 should-fix), re-review of the fixes (1 must-fix, 9 should-fix), all fixed (`docs/plans/reviews/m1-p1-plan-review.md`, `m1-p1-plan-review-2.md`) |
| Stop 1: owner approves phase map and P1 plan | done, 2026-11-29: approved with the recommendations; D-107 (`numpy`), D-108 (`lxml`), D-109 (`input_fingerprint` bytes); seven phases; Task 1's two reversed sentences approved |
| P1 Storage and records: implementation | wave 0: Task 2 done (ae740e7), Task 3 done (7b6f4f0; numpy 2.5.5 in both locks); Task 1 spec edits written, spec review running; CI on 7b6f4f0 running |
| P2 Ingestion: plan (coordinator approval) / implementation | not started |
| P3 Corpora, configuration and models: plan / implementation | not started |
| P4 Retrieval and query: plan / implementation | not started |
| P5 Operations and evaluation: plan / implementation | not started |
| P6 Interfaces: plan / implementation | not started |
| P7 Release and exit (ask-first items) | not started |
| M1 complete | not started |

### Reviews

| Unit | Reviewer | Outcome |
|---|---|---|

### Deferred findings

| Finding | Outcome |
|---|---|
