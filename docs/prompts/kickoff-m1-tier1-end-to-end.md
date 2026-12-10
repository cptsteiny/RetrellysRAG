# Kickoff: milestone M1 (Tier 1 end to end), built in phases

Use this prompt to start a new session cold. M1 is the first usable release: a person or
agent adds documents and gets attributed, verified evidence back, with the safety,
approval and recovery machinery in place (spec 16 section 4). It holds 1,018 requirement
IDs, given to seven phases and the interim phase I1 (test and CI foundation, between P1 and
P2; D-112) by the phase map `docs/plans/2026-11-29-m1-phases.md`. M0 is complete.

**Session setting.** The next session writes the P2 plan: Opus at **high** effort
(CLAUDE.md). Implementation sessions run at medium effort; closes, planning and spec work
at high.

## Authority (from the owner)

Granted without asking again:

- Every task, wave, review and fix of an approved phase plan, sub-agents and local commits
  included. Pushes happen at check-ins (CLAUDE.md rule 9; D-111, D-112).
- Writing the plans of P2 to P7, and approving each once the `plan-reviewer` finds no
  must-fix issue and it stays inside the approved specs and decisions; tell the owner.
- Low-risk deviations in the spirit of M1 (reorder, split or merge tasks; helper code; a
  defect fixed on the way), each recorded in the task report.
- Spec clarifications of behaviour chosen while building, without changing a decision:
  `spec-writer`, `spec-reviewer`, a CH row, and tell the owner.
- Placing deferred work in a later milestone with its own requirement ID.

Come to the owner only for:

1. **Ask first** (rule 8), stating time and disk: model or dataset downloads, the floor
   embedder included; benchmarks (STO-340, RDM-114); installs outside the uv environment,
   the plugin into a host included; the release build (SEC-306); manual runs on the owner's
   or a rented machine (RDM-110, spec 02 open point 10); the phase map's section 7.
2. **Decisions:** a conflict with a decision-log entry (`change-decision`), a licence outside
   SEC-301's allow-list, a blocker, a finding that risks data loss or safety (rule 11).
3. **A material departure** from an approved plan: a requirement dropped or postponed, a
   public interface other phases rely on, a change of scope.
4. **Truly blocked:** what you tried, the options, your recommendation.

## Start here

1. Read `CLAUDE.md`, `docs/README.md`, `docs/specs/README.md`, `docs/changes.md`, the whole
   decision log (D-001 to D-113 and the working agreements; the next entry is D-114), every
   `docs/plans/m*-lessons.md`, and `.claude/rules/`.
2. Read the phase map: section 1 (rules for every phase), section 3 "P2 Ingestion" and "P3"
   (two P2 tasks wait on named P3 tasks), sections 4 to 6 (P2's IDs, the M1 parts of M0
   requirements, the M0 carry-forward), section 7. The P1 and I1 plans are finished and
   frozen.
3. Run `git status`, `git log --oneline -15`, `uv run pytest` (parallel, about 80 s),
   `uv run pytest --serial` (6 tests) and `uv run python tools/doc_check.py open-items`. Tell the
   owner in a few lines what this session will do, then do it.
4. Run `start-milestone` section 3 for the P2 plan; the deferred findings placed in P2
   (below) go into it.

## How sessions follow each other

Planning, implementation and each close are separate sessions (CLAUDE.md rule 2); each
rewrites this prompt for the next and stops. After P7, `close-phase` runs M1's exit checks.

## Rules that bite hardest

- Test first (rule 3): the report quotes the red run; a test of existing code fails on the
  old code in a scratch worktree, never with `git stash`.
- A new dependency: licence checked (rule 5), register entry with its release history read
  first (`register_check.py`). A lock change moves cutoff and refresh date together. P2
  adds the parser packages of spec 03 section 8.3.
- Tests never download a model or call a paid API: fakes behind the protocols.
- Every test is in one capability suite and within the time budget (RDM-222 to RDM-224);
  a plan names each task's suites. CI runs the full matrix on every code push (D-112).
- Shared tree: never `git stash`, `checkout -- <path>`, `reset` or `clean`; tasks of one
  wave touch disjoint files; commit by path.
- No personal names, emails or local paths in committed files (RDM-226); spec 16 holds no
  dates (RDM-004).

## Sub-agents: model and effort

At most four in flight; each writes its output to a file and returns a short summary.
Choose type, model and effort by the work, quality first, and set both on every dispatch.
After a usage limit, re-dispatch a stopped task from its report and the files on disk.
Tell the owner at once of an agent waiting on a permission prompt; never claim a result
before its notification arrives; update the state below after every sub-agent, and commit.

| Work | Agent | Starting point |
|---|---|---|
| Phase plan detail; plan review | `general-purpose`; `plan-reviewer` | Opus, high |
| A task of a plan; a review fix | `implementer` | The plan's model table: Opus high for storage, concurrency, crash safety, security and public interfaces; Sonnet for contained work |
| Unit review | `code-reviewer` | The plan's review-units table |
| Spec change or clarification | `spec-writer`, then `spec-reviewer` | Opus, high |
| Licence and release-history check | `researcher` | Sonnet, high (web only) |

## State

| Phase | Status |
|---|---|
| P1 Storage and records | Closed (CH-016, CH-038). Lessons in `docs/plans/m1-lessons.md`; open questions `docs/plans/reviews/m1-p1-open-questions.md` |
| I1 Test and CI foundation | Closed (CH-041). The suite runs in about 80 s on 8 workers (2,136 tests; it took 10 min serial before I1), split into six capability suites, budgeted (RDM-224); the repository is public; CI runs the full matrix on every code push and a short Linux job on documents. Times in `docs/plans/reports/i1-parallel-baseline.md`; lessons in `docs/plans/m1-lessons.md`; open questions `docs/plans/reviews/m1-i1-open-questions.md` |
| P2 Ingestion | Next: plan to write (`start-milestone` section 3) |
| P3 to P7 | Not started; no plan written |

## What is open

The repository is public; `main` tracks the remote `public`. Push at check-ins only (D-112).
Never push `private-main` or to the remote `archive`, which hold the private history. The
repository's own git identity is the account name and its noreply address; a privacy scan
reads the owner's identity with `git config --global`.

CI on I1's closing commit `0f39665`: push run 48501767283 and hand run 48501946076 green on
all seven jobs, the event-based STO-230 test (Q-5) and the ruff scope test (Q-21) included;
budget 0 unmarked over 2 s, 127 s of 300 s (`docs/plans/reports/m1-i1-close-ci-budget.md`).
Nothing waits for a hosted run.

No question waits for the owner. The Code of Conduct keeps its issue route for a private
report until P7's contribution intake (owner, 2026-12-10; open question Q-20).

## Deferred findings

Each row is a clause of an existing requirement; the plan of the named phase takes it in.
Exit tests: `docs/plans/reviews/m1-p1-open-questions.md` (Q-3 to Q-22) and
`docs/plans/reviews/m1-i1-open-questions.md` (rows marked I1).

| Finding | Requirement | Phase | Outcome |
|---|---|---|---|
| R9-F9: the expiry pass visits unchanged sources too | DAT-077 | P2 | Placed, P2 |
| DAT-104: ingestion computes `line_count` with `line_count_of` | DAT-104 | P2 | Placed, P2 |
| A re-embed list lost between commit and enqueue; a header change while `index.dense` is off | Spec 04 open point 13 | P2 planning | Placed, P2 planning |
| R7-N3: only `_WriteWatch` calls `set_authorizer` (source scan); re-install cost at most 10% | STO-348 | P2; cost in P7 | Placed, P2 and P7 |
| R3-F5: a derived change of `index.lexical` discards a keyword rebuild | STO-283 | P3 | Placed, P3 |
| FB2-F3: a per-key order for each restrictive key | CFG-116, CFG-118 | P3 | Placed, P3 |
| FB-12: history-off jobs per switch; `ctx.now` and `history_searchable` read together | DAT-074 | P3 | Placed, P3 |
| Snapshot-taking writers | STO-014 | P3 | Placed, P3 |
| FB3-F2: the embed job raises the `embeddings` epoch on rejected-only batches | STO-104 | P4 | Placed, P4 |
| FB7-R4-2: a coded error and hint on a damaged keyword index | MST-100 | P4 | Placed, P4 |
| Task 23: the result cache drops on `on_relocated` too | STO-153 | P4 | Placed, P4 |
| RF14-N1: a retried relocation's `previous_path` repair under a new lease | STO-155 | P5 | Placed, P5 |
| R12-F3b: a `cancel` at a requeue keeps the worker's run report | MST-093 | P5 | Placed, P5 |
| Q-4 (I1): whether `doctor` or the busy hint names a holder stopped inside a registry write (a new feature, asked of the owner then) | STO-055 | P5 planning | Placed, P5 planning |
| R10-F1: the server follows a relocation | STO-155 | P6 | Placed, P6 |
| Task 6: tool writers pass their snapshot to the cross-key check | CFG-103 | P6 | Placed, P6 |
| `check_corpus_write` class and scope checks (step 4) | CFG-251 | P6 | Placed, P6 |
| FB6-N1: a server-side holder frees `worker.lock` on a found loss | STO-195 | P6 | Placed, P6 |
| Q-18, Q-20 (I1): contribution intake (templates, `CODEOWNERS`, Dependabot version updates, a pull-request ruleset, the Code of Conduct's private route) | RDM-227 | P7 | Placed, P7 |
| Q-19 (I1): the release build replaces the README notice and sets `README_NOTICE_REQUIRED` to `False` | RDM-227 | P7 | Placed, P7 |
| Q-14 (I1): both CI workflows run `trace_check.py --milestone M1` | RDM-225 | P7 (M1 close) | Placed, P7 |
| TIR-125: the follow-on steps of a delegated `prefix` job | Spec 04 open point 14 | M4 planning | Placed, M4 planning |
| R9-F5: dependents of a replaced or rewritten artifact | Spec 04 open point 12 | M5 planning, M6 at the latest | Placed, M5 planning |

## Check-ins

A check-in is a safe point to compact or start a new session from this prompt: no
sub-agent in flight, all audited, committed and pushed, "Resume here" current, the owner
told (CH-011). The P2 plan sets P2's check-ins; a planning session has none.

**Resume here:** I1 closed; write the P2 plan (`start-milestone` section 3).

## The next step

1. Plan P2 in its own session (Opus, high; `start-milestone` section 3; the phase map's
   section 3). It takes the P2 rows above and the ordering of the two tasks that wait on
   P3. Then approve it after a `plan-reviewer` pass with no must-fix finding, rewrite this
   prompt for P2's implementation (Opus, medium) and stop.
