# M1 I1 Task 15: Process documents (D-112)

Documents only; no code, no tests added. Test-first and the red run do not apply: the
guards are the existing documentation checks, run after the edits.

## Checklist

| Item | File | What changed | CH |
|---|---|---|---|
| CLAUDE.md | `CLAUDE.md` | Commands table: full parallel run, `--serial`, one suite (`--suite`, six names), 3.12, `-n 0` for one test. Rule 3: a test that would pass with its requirement broken does not count. Rule 9: pushes at check-ins (coordinator only), CI on every code push, GitHub noreply address, paused-CI text removed. "Where things are" drops `docs/reference/` | CH-030 |
| testing rule | `.claude/rules/testing.md` | New section "Speed and parallel safety" (timing fixture and scan, tick-counted negatives, markers `process`/`serial`/`slow`, 2 s budget, no process-wide state, lease kit, template database); "Three systems" says CI runs on every code push; planted-fault record under "Test first, and prove it"; "Shared working tree": a spec edit runs the `docs`, `config` and `pipeline` suites | CH-030 |
| implementer | `.claude/agents/implementer.md` | Inner loop on the task's suites; before hand-back the full parallel run and `--serial` on 3.13 (3.12 is the coordinator's); markers for new tests; planted-fault record in the report | CH-031 |
| code-reviewer | `.claude/agents/code-reviewer.md` | "Test value" and "Test cost" bullets | CH-031 |
| spec-writer, spec-reviewer | agent files and `docs/prompts/agent-spec-*.md` | Read-only test command is `uv run pytest -q --suite docs --suite config --suite pipeline` (replaces the directory list) | CH-031 |
| start-milestone | `.claude/skills/start-milestone/SKILL.md` | Section 3: a plan names each task's suites; section 5: one parallel full run per wave, `--serial` and 3.12 at review units and check-ins, push at check-ins | CH-032 |
| close-phase | `.claude/skills/close-phase/SKILL.md` | Checks include `--serial`, hosted matrix green on the closing commit and the budget report filed; lessons include the suite-time trend; status step updates the README roadmap (RDM-227); paused-CI and "complete locally" text removed; step 6 pushes at the close's last check-in | CH-032 |
| plan-reviewer | `.claude/agents/plan-reviewer.md` | Must-fix row "Suites and timings" | CH-031 |
| Working agreements | `docs/decisions/decision-log.md` | Paused-CI item replaced in place by D-112's practice | CH-033 |
| WORKFLOW.md | `WORKFLOW.md` | New section 5 "Tests, CI and pushes" (later sections renumbered; no other document cites them); chart says "hosted matrix green" and shows I1; the push/CI row of "What needs you" updated | CH-030 |
| docs/README.md | `docs/README.md` | Convention "Test runs name a suite"; `reference/` dropped from the tree and table (the directory does not exist) | CH-030 |
| Memory entry | not done | Outside the repo; left to the coordinator as instructed | |

## Decision log: in place, not a new entry

The "Working agreements" list is living and edited in place (`docs/README.md`, conventions;
CH-001); the paused-CI agreement was an item of that list, not a decision entry. So I edited
the item, dated "From 2026-12-06 (owner)" like its neighbours, and added no entry.

## Deviations and notes

- The plan names `docs/prompts/agent-implementer.md` and a code-reviewer brief. Neither file
  exists; the agent files `.claude/agents/implementer.md` and `code-reviewer.md` are the briefs.
  Only the existing briefs `agent-spec-writer.md` and `agent-spec-reviewer.md` were edited.
- `docs/README.md` mentions no test runs, so the plan item became a short convention paragraph
  that points to the suites. Removing `reference/` from its tree is beyond the plan's list but
  follows the CLAUDE.md change (the directory does not exist); decision-log and plan records that
  cite it are left as records.
- CLAUDE.md rule 9 keeps "never push" for sub-agents and lets the coordinator push at check-ins.
- Four CH rows (CH-030 to CH-033), one per document group. CH-030 was the next number when
  written; Task 14 works in the same tree and may also add rows, so a renumbering collision is
  possible at commit.
- Commands tried: `--suite docs --serial`, `--suite config -n 0 <file>`, `--isolated --python 3.12
  --suite docs`, and the combined three-suite run (all exit 0).

## Checks run (all exit 0)

- `uv run pytest -q --suite docs --suite config --suite pipeline`: 807 passed
- `uv run python tools/spec_check.py`: 0
- `uv run python tools/doc_check.py decisions`: 0
- `uv run ruff check`: All checks passed
- `uv run pytest -q`: 1995 passed (71 s); `uv run pytest --serial -q`: 7 passed
- Not run: Python 3.12 full suite (only `--suite docs` on 3.12: 476 passed).

## Open items

- Memory entry "no CI until go-ahead": the coordinator removes it.
