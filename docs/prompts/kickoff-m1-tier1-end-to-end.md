# Kickoff: milestone M1 (Tier 1 end to end), built in phases

Use this prompt to start a new session cold. M1 is the first usable release: a person or
agent adds documents and gets attributed, verified evidence back, with the safety,
approval and recovery machinery in place (spec 16 section 4). It holds 1,017 requirement
IDs, given to seven phases and the interim phase I1 (test and CI foundation, between P1 and
P2; D-112) by the phase map `docs/plans/2026-11-29-m1-phases.md`. M0 is complete.

**Session setting.** The owner runs the coordinator on Opus: high effort for a close, for
planning and for spec work; medium effort for implementation (CLAUDE.md, sub-agents).

## Authority (from the owner)

Granted without asking again:

- Every task, wave, review and fix of an approved phase plan, sub-agents and local commits
  included. Nothing is pushed until I1's Task 4 publishes the repository with the owner;
  after that, pushes happen at check-ins (CLAUDE.md rule 9; D-111, D-112).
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
   phase must test) and the plan of the phase at hand. The P1 plan
   (`docs/plans/2026-11-29-m1-p1-storage-core.md`) is finished and frozen.
3. Read the skill the next step names: `close-phase`, or `start-milestone` (section 3 for a
   phase plan, section 5 for implementation).
4. Run `git status`, `git log --oneline -15`, `uv run pytest -q` (about ten minutes, serial, until I1 makes the suite parallel) and
   `uv run python tools/doc_check.py open-items`. Tell the owner in a few lines what this
   session will do, then do it.

## How sessions follow each other

Planning and implementation are separate sessions (CLAUDE.md rule 2; working agreements).

| Session | Does | Ends by |
|---|---|---|
| Planning | Writes a phase plan, its `plan-reviewer` pass and fixes, and the spec clarifications it names with their review; the coordinator approves it (P2 onward) | Updating this prompt for that phase's implementation, committing, and stopping |
| Implementation | Builds the phase from its approved plan, wave by wave, with a `code-reviewer` pass per review unit (`start-milestone` section 5) | Handing the end to `close-phase` |
| Close | Runs the `close-phase` skill: completion checks, lessons into `docs/plans/m1-lessons.md`, the open-question sweep, status in place, this prompt rewritten for the next step | Committing and stopping |

The next phase's plan may be drafted while the current phase is built; its implementation
starts in a new session after this prompt is updated for it. After P7, `close-phase` runs
M1's exit checks (RDM-100, RDM-101, RDM-110 to RDM-114) and records M1 in spec 16.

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

- After a usage limit, the next session reads this prompt and `git status` and re-dispatches
  a stopped task from its report and the files on disk (within one session, SendMessage).
- An agent waiting on a permission prompt: tell the owner at once.
- Never claim an agent's result before its notification arrives.
- Keep the state below current after every sub-agent completes, and commit it.

## State

| Phase | Status |
|---|---|
| P1 Storage and records | Complete locally: 91 requirements (STO-347 added by D-110), reviews R1 to R12 closed, checks 1 to 6 pass on macOS with Python 3.13 and 3.12; check 7 (CI) carried to I1 Task 16 (D-111). Not yet closed by `close-phase` |
| I1 Test and CI foundation | Plan `docs/plans/2026-12-06-m1-i1-test-ci-foundation.md` (16 tasks, check-ins C1 to C4); content agreed by the owner (D-111 to D-113); starts after P1's close |
| P2 Ingestion | Plan not written |
| P3 Corpora, configuration and models | Not started |
| P4 Retrieval and query | Not started |
| P5 Operations and evaluation | Not started |
| P6 Interfaces | Not started |
| P7 Release and exit | Not started |

Each P1 task's report is in `docs/plans/reports/m1-p1-*.md`; each review's findings and
outcomes are in its file under `docs/plans/reviews/m1-p1-*.md`; the history of this prompt
is in `docs/changes.md` (CH-009).

## What is open

CI stays paused until I1's Task 4 publishes the repository (D-111): commit locally, push
nothing, start no CI run before then. P1 closes "complete locally" and its check 7 moves to
I1 (first row below).

### Deferred findings

| Finding | Target | Outcome |
|---|---|---|
| P1 check 7: CI green on Windows, macOS and Linux, Python 3.12 and 3.13 | I1 Task 16 (D-111) | Open: runs on the public repository. The run also proves the STO-163 and STO-193 flake fixes on Windows and re-checks R10's give-up path (48ba9ef) |
| PR-25: RDM-102 names "the M0 parts of PLG-912", whose map row is not marked `parts` | Next spec 16 change | Open: wording, no effect on M1 |
| R3-F5: a derived change of `index.lexical` (through `tiers.tier`) must also discard a keyword rebuild | P3 planning (tier and switch keys) | Open |
| FB2-F3: the fallback for a held key with no order can be stricter than both layers | P3 (per-key order) | Open |
| FB7-R3-2: `layer_values` blocks removing a row | P3 (first key with `layer_values`) | Open |
| FB3-F2: the embed job raises the `embeddings` epoch when the returned ids or `rejected` are non-empty | The embed job (P4 in the phase map) | Open |
| FB7-R4-2: a hint on a raw keyword database error | P4 planning (keyword leg) | Open |
| Task 23: P4's result cache drops on `on_relocated` as well as `on_change` | P4 planning | Open |
| R9-F9: the expiry pass visits unchanged sources too | P2 planning | Open |
| DAT-104: ingestion computes `line_count` with `line_count_of` | P2 (DAT-100 to DAT-104) | Open: P1 holds the repository check and its test |
| Spec 04 open point 13: a re-embed list lost between the commit and the enqueue; a header change while `index.dense` is off | P2 planning | Open: P1 states the gap in code comments only |
| RF14-N1: a retried relocation's `previous_path` repair works only under the lease generation that failed | P5 (OPS-161, OPS-162) | Open |
| Task 6: P6's tools pass their snapshot to the write-time cross-key check (CFG-103) | P6 | Open: the argument exists |
| Spec 12: `check_corpus_write` makes no class or scope checks of CFG-251 step 4 | P6 planning (`config` tool) | Open |
| FB6-N1: one try at freeing `worker.lock` on a found loss; a server-side holder keeps it until it touches the corpus again | P6 (server holder task) | Open |
| R10-F1: the server follows a relocation as the worker does | P6 planning | Open: the worker part is fixed |
| FB-12: the history-off job clears only versions superseded at or before its `created_at`; every off switch enqueues one; a commit reads `ctx.now` and `history_searchable` together | P6 planning | Open |
| R10-N5 follow-up: STO-282 could say orphan collection creates and removes `tmp/purge-*` files | Next spec 02 change | Open: wording |
| TIR-125, spec 04 open point 14: the follow-on steps of a delegated `prefix` job | M4 planning | Open |
| R9-F5: dependents of a replaced or rewritten artifact (spec 04 open point 12) | M5 planning, M6 at the latest | Open |
| R12-F3b: a `cancel` that wins at a preemption, stop, yield or release requeue writes an empty run report (MST-093) | End of M1 (P7) | Open: pass the worker's report through those requeues, test first |
| R7-N3: the cost of re-preparing statements after the authorizer is re-installed | None yet: the review named a "P8", which M1 does not have | Open: place it at P1's close |
| Spec 16 open points 6, 7, 11, 12, 13 and 15 are settled placements; `tests/docs/test_roadmap_rules.py` reads 6 and 7, and RDM-141 (hashed in the RDM-201 snapshot) cites 15 | P1 close (`sweep-open-questions`) | Open: move them into the body with the test and the snapshot updated (CH-010) |
| Spec 15 section 21: specs 03 and 14 do not yet create files through `private_dir` and `private_file` (SEC-220); spec 09 does not yet put the standing instruction in prompt templates (SEC-017) or run `check_model_files` before each load | P1 close (`sweep-open-questions`) | Open: needs an owner spec change in specs 03, 09 and 14 (CH-008) |

## Check-ins

A check-in is a safe point to compact the context (`/compact`) or start a new session from
this prompt: no sub-agent in flight, every review audited, all work committed, this prompt
current (CH-011). Each phase plan lists its check-ins (C1, C2, ...), about two waves apart
`[CAL]`. The close has two: after its lessons and after its open-question sweep. At each one
the coordinator commits, updates "Resume here" and tells the owner. It also stops at an
unplanned check-in when a session has run long.

**Resume here:** P1's close, step 3 (open-question sweep). Steps 1 (checks 1 to 6 pass
locally, the 3.12 run to confirm; check 7 carried to I1) and 2 (lessons in `docs/plans/m1-lessons.md`,
applied, CH-014) are done; the sweep's inventory draft is
`docs/plans/reviews/m1-p1-open-questions.md`.

## The next step

1. Close P1 with `close-phase` in a new session (Opus, high). The close is "complete
   locally"; check 7 moves to I1 Task 16. The close gives each row above a requirement ID,
   a milestone and an exit test where it lacks one, writes P1's lessons (including the
   test-suite and CI findings of `docs/prompts/test-and-ci-audit-2026-12.md`) and rewrites
   this prompt for I1's implementation.
2. Then implement I1 in its own session (Opus, medium; the I1 plan; `start-milestone`
   section 5; check-ins C1 to C4). Tasks 4 and 5 need the owner present.
3. Then close I1 with `close-phase`, and plan P2 in its own session (Opus, high;
   `start-milestone` section 3; the phase map's section 3). No P2 plan exists yet; it
   takes the P2 rows above.
