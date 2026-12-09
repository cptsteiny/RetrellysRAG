# RetrellysRAG

A retrieval plugin for AI agents that scales its own complexity to the job: six
tiers from plain keyword-plus-embedding search up to knowledge-graph retrieval,
escalating only when the corpus and the queries justify it. It ships as a Python
MCP server wrapped by a Claude Code plugin, with a `retrellys` command-line tool.
License: Apache-2.0.

## Where things are

| Path | What it holds |
|---|---|
| `WORKFLOW.md` | The owner's manual: the development flow as a chart, what comes next, what to type. |
| `docs/README.md` | Map of the documentation and its conventions. Read this first. |
| `docs/specs/` | The specification. `00-master-spec.md` defines everything shared; `README.md` lists each file and its status. |
| `docs/decisions/decision-log.md` | Every settled design decision. Binding. |
| `docs/changes.md` | The history of every living document, one `CH-NNN` row per change. |
| `docs/research/` | Sourced research the specs cite. `benchmarks/` holds raw measurements. |
| `docs/plans/` | One implementation plan per roadmap milestone. |
| `docs/prompts/` | Kickoff prompts for sessions and standing briefs for sub-agents. |
| `src/retrellysrag/`, `tests/` | Code and tests (from milestone M0 onward). |

Current status: check `docs/specs/README.md` for spec status and
`docs/specs/16-roadmap.md` for milestones. Do not assume; look.

## Rules that always apply

1. **Decisions are binding.** The decision log wins over any spec, plan or code.
   To change a decision, propose it to the user; once agreed, add a new log entry
   that names the one it supersedes, then update every affected spec. Never edit
   an existing entry. Use the `change-decision` skill.
2. **Spec, then plan, then code.** No implementation work on a milestone until its
   specs are approved and its plan in `docs/plans/` is approved. Use the
   `start-milestone` skill. Planning and implementation are separate sessions: the
   session that finishes a plan (or a phase plan) updates the kickoff prompt in
   `docs/prompts/` and stops; implementation starts in a new session from that prompt.
   Steps in an approved plan or kickoff, and low-risk deviations within their spirit,
   need no new approval. Keep the kickoff short and current: update its state after
   every sub-agent completes, then commit. Every plan marks **check-ins** about two
   waves apart, safe points to compact the context or start a new session; the
   coordinator stops at each one and tells the owner (`start-milestone`, section 5).
3. **Test first, traced to the spec.** Write the test before the code it covers.
   Every test names the requirement ID it verifies (for example `ING-012`). A test
   that would pass with its requirement broken does not count (D-112). A milestone is
   complete only when every requirement it covers has a passing test.
4. **Design interactively.** For a decision with real trade-offs, bring the user
   two to four options with a recommendation. Check facts yourself instead of
   asking. Record what is decided.
5. **Permissive dependencies only.** Before adding any dependency or model, check
   its license. Bundled dependencies must be MIT, Apache-2.0, BSD or similar.
   Copyleft or restricted tools may only be optional extras. Known traps are
   listed in `docs/research/04-ingestion-and-storage.md` and `03-models.md`.
6. **CPU-only is a supported baseline.** Defaults must work on 4 cores and 16 GB
   with no GPU. Heavier options stay selectable with a stated cost.
7. **Target platforms:** Windows, macOS, Linux. Python 3.12 or 3.13 managed by uv.
   Never rely on the system Python.
8. **Take care of this machine.** Do not install anything outside the project's uv
   environment, download models or datasets, or run benchmarks without asking
   first and stating the time and disk needed. Clean up afterwards.
9. **Git.** Commit locally at natural checkpoints. Never force-push, reset or
   delete branches without being asked. The coordinator pushes at check-ins, never
   after every commit, and sub-agents never push (D-112). CI runs the full matrix on
   every push that changes code and a short Linux job when only documents change.
   Commits use the GitHub noreply address (D-111), read from git configuration and
   never written into a file.
10. **Privacy.** No personal names, email addresses or local user paths in
    committed files.
11. **Review before moving on.** A milestone's tasks are grouped into review units
    (one task, or a set of connected tasks). When a unit is implemented, a
    `code-reviewer` sub-agent reviews it adversarially before the next connected
    unit starts. The coordinator audits every finding and decides one of: fix now
    (directly, or by an `implementer` whose fix is reviewed again), defer to the
    end of the milestone, defer to a later milestone (with its own requirement and
    milestone), or stop and bring it to the user. Blockers and anything touching a
    decision go to the user. See the `start-milestone` skill, section 5. Every
    deferral gets a requirement ID, a milestone and an exit test; "later" with no
    home is not allowed. At a phase or milestone close (the `close-phase` skill):
    reword minutiae, fix in-scope material gaps, roll the rest forward with IDs.

## Sub-agents

- At most four in flight, when the work's dependencies allow running them in
  parallel (tasks whose inputs are done and whose files do not overlap).
- Models: Opus, Sonnet or Haiku. Fable only when the coordinator itself runs on
  Fable (owner, 2026-11-30).
- The coordinator chooses every sub-agent's type, model and effort by its own
  judgement of the work, quality first and then cost, and sets the model and the
  effort explicitly on every dispatch. The model and effort in a plan, a kickoff
  or an agent file are suggestions and defaults, not rules (owner, 2026-11-21 and
  2026-11-30).
- The owner runs the coordinator on Opus at high effort for planning, design and
  spec work, and at medium effort for implementation. Each kickoff prompt states
  which one its session expects.
- Research briefs are web-only and give a time target.
- Every sub-agent writes its output to a file in the repo and returns a short
  summary, so work survives a session limit.

| Agent | Use it for |
|---|---|
| `spec-writer` | Drafting or revising one spec file. |
| `spec-reviewer` | Checking a spec file against the decision log and master spec. |
| `researcher` | Sourced web research written to `docs/research/`. |
| `implementer` | One task from an approved plan, test first; also review fixes. |
| `code-reviewer` | Adversarial review of one review unit; findings to `docs/plans/reviews/`. |
| `plan-reviewer` | Checking a plan or phase plan against the specs, the roadmap map and the decision log before it is approved. |

Skills: `start-milestone` (plan, kickoff, implement), `change-decision` (a decision
and its spec changes), `close-phase` (end of a phase or milestone: checks, lessons,
open questions, next kickoff), `sweep-open-questions` (collect every open item,
carry the answered ones through, bring the rest to the owner).

## Commands

These apply once the project skeleton exists (milestone M0).

| Task | Command |
|---|---|
| Install dependencies | `uv sync` |
| Run the full suite (parallel workers, leaves out `serial` tests) | `uv run pytest` |
| Run the `serial` tests, in one process | `uv run pytest --serial` |
| Run one capability suite while working | `uv run pytest --suite docs` (also `config`, `storage-core`, `storage-process`, `interfaces`, `pipeline`; repeat the flag for several) |
| Run tests on Python 3.12 | `uv run --isolated --python 3.12 pytest` (keeps `.venv` on 3.13) |
| Debug one test on one process | `uv run pytest -n 0 tests/path/test_file.py::test_name` |
| Lint | `uv run ruff check` |
| Format | `uv run ruff format` |

## Writing documents

Plain, direct language. Small files. Tables for parallel items. Every threshold is
marked `[LIT]` (supported by cited evidence) or `[CAL]` (a starting value to
calibrate). No placeholders: an unsettled point goes in the file's "Open points"
section.

**Living documents say what is true now.** Specs, plans, phase maps, lessons files,
kickoffs, standing briefs, rules, agent files, skills and this file are edited in
place: no dated updates, addenda or settled open points kept as history. Each change
gets a `CH-NNN` row in `docs/changes.md`; where a reader needs the reason, end the
sentence with `(CH-NNN)` or `(D-NNN)`. **Records** (decision-log entries,
`docs/changes.md`, review files, agent reports, research) are only added to at the
end, except to correct an error. Details: `docs/README.md`, conventions.
