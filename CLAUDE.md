# RetrellysRAG

A retrieval plugin for AI agents that scales its own complexity to the job: six
tiers from plain keyword-plus-embedding search up to knowledge-graph retrieval,
escalating only when the corpus and the queries justify it. It ships as a Python
MCP server wrapped by a Claude Code plugin, with a `retrellys` command-line tool.
License: Apache-2.0.

## Where things are

| Path | What it holds |
|---|---|
| `docs/README.md` | Map of the documentation and its conventions. Read this first. |
| `docs/specs/` | The specification. `00-master-spec.md` defines everything shared; `README.md` lists each file and its status. |
| `docs/decisions/decision-log.md` | Every settled design decision. Binding. |
| `docs/research/` | Sourced research the specs cite. `benchmarks/` holds raw measurements. |
| `docs/plans/` | One implementation plan per roadmap milestone. |
| `docs/prompts/` | Kickoff prompts for sessions and standing briefs for sub-agents. |
| `docs/reference/` | Material supplied by the project owner. Informative only. |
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
3. **Test first, traced to the spec.** Write the test before the code it covers.
   Every test names the requirement ID it verifies (for example `ING-012`). A
   milestone is complete only when every requirement it covers has a passing test.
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
9. **Git.** Commit locally at natural checkpoints. Never push, force, reset or
   delete branches without being asked.
10. **Privacy.** No personal names, email addresses or local user paths in
    committed files.
11. **Review before moving on.** A milestone's tasks are grouped into review units
    (one task, or a set of connected tasks). When a unit is implemented, a
    `code-reviewer` sub-agent reviews it adversarially before the next connected
    unit starts. The coordinator audits every finding and decides one of: fix now
    (directly, or by an `implementer` whose fix is reviewed again), defer to the
    end of the milestone, defer to a later milestone (with its own requirement and
    milestone), or stop and bring it to the user. Blockers and anything touching a
    decision go to the user. See the `start-milestone` skill, section 5.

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

## Commands

These apply once the project skeleton exists (milestone M0).

| Task | Command |
|---|---|
| Install dependencies | `uv sync` |
| Run tests | `uv run pytest` |
| Run tests on Python 3.12 | `uv run --isolated --python 3.12 pytest` (keeps `.venv` on 3.13) |
| Run one test | `uv run pytest tests/path/test_file.py::test_name` |
| Lint | `uv run ruff check` |
| Format | `uv run ruff format` |

## Writing documents

Plain, direct language. Small files. Tables for parallel items. Every threshold is
marked `[LIT]` (supported by cited evidence) or `[CAL]` (a starting value to
calibrate). No placeholders: an unsettled point goes in the file's "Open points"
section.
