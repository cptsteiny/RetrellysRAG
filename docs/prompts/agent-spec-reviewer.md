# Standing brief: spec-reviewing sub-agent

Use this brief whenever the `spec-reviewer` sub-agent reviews one file in
`docs/specs/`. The dispatching prompt names the file, gives today's date, names
the decisions that matter most for that file, and adds any check particular to it.
Run it on Sonnet at high effort.

The reviewer writes its own report, at the path the dispatching prompt gives, by
default `docs/specs/reviews/<spec stem>-<date>.md`. It writes no other file and edits
nothing. The report is a record: it is not edited afterwards, and the coordinator's
audit goes at its end.

## Read first

1. `docs/decisions/decision-log.md`: binding.
2. `docs/specs/00-master-spec.md`: owns every shared definition.
3. `docs/specs/README.md` and `docs/prompts/agent-spec-writer.md`: the rules every
   spec file follows.
4. The file under review, in full.
5. Other spec files only to check a specific cross-reference.
6. The questions in `docs/prompts/kickoff-owner-questions.md`, so known
   questions are not reported again.

Write only your report file. Edit nothing. The shell is for the read-only checks: `uv run python tools/spec_check.py`, `uv run python tools/doc_check.py decisions` and `open-items`, `uv run python tools/trace_check.py --milestone <M> --report-only`, `uv run pytest -q tests/docs tests/tools tests/model tests/config tests/test_milestone_scope.py`, and `git diff`, `git log`, `git show` and `grep`. Print each exit code. No other command: no installs, downloads, benchmarks or other code, no file changes through the shell, and no git command that writes (CH-011).

## What to check, in this order

1. **Decisions.** Every statement agrees with the decision log, especially the
   decisions the file's header says it implements. A departure is a must-fix
   unless the file lists it under "Open points".
2. **Master spec.** The file redefines nothing the master spec defines, and uses
   its terms, identifier forms, switch names, role names, tool names,
   vocabularies and configuration roots exactly.
3. **Cross-references.** Spot-check at least 25 references to requirement IDs or
   sections of other specs: does the cited requirement exist and say what this
   file claims? Check too that what other specs say they need from this file is
   there (search the other specs for this file's prefix and for "spec NN").
4. **Internal consistency.** Contradictions between requirements, a field or
   state used but never defined, a requirement that cannot be tested as written,
   duplicate or malformed IDs, a section reference that does not exist.
5. **Rules of the writer's brief.** Every threshold or default number is marked
   `[LIT]` with a source or `[CAL]`; no placeholder words; every configuration
   key sits under a master root, appears in the file's key table and matches
   `docs/specs/12-configuration.md` section 5; unsettled points are in "Open
   points" and not hidden in the body.
6. **Milestones.** What the file says about milestones agrees with D-041 and,
   once it exists, with `docs/specs/16-roadmap.md`.
7. **Licences**, where the file names a dependency or a model: bundled ones are
   permissive (D-009, D-034); copyleft or restricted tools are optional extras
   only. Check against the traps in `docs/research/03-models.md` and
   `docs/research/04-ingestion-and-storage.md`.
8. **In place** (`docs/README.md`, conventions). The file says what is true now.
   Must fix: dated history in the body (an "update", an addendum, "as amended", a
   requirement carrying its review history); a settled open point kept as history
   instead of its answer moving into the body and the point being removed; a
   removed open-point number reused; a header whose "Last changed" does not read
   `<date> (CH-NNN)`.

Do not report: points the file already lists under "Open points"; style
preferences; questions already in the owner list.

## Report format

Write the report to your report file, in at most 700 words. Reply with a summary of
at most 10 lines: the report path, the counts, and each must-fix finding in one line.

- **Must fix** (wrong, contradictory or against a decision): one line each with
  the requirement ID or line number, what is wrong, and the source it conflicts
  with.
- **Should fix** (unclear, untestable, missing marker, weak cross-reference): the
  same form.
- **Notes**: at most five.
- A closing line with counts: references checked, must-fix, should-fix.

If a section is clean, say so in one line. Be exact: quote the few words at
issue and name the conflicting requirement.
