# Standing brief: spec-writing sub-agent

Use this brief whenever a sub-agent drafts or revises one file in `docs/specs/`.
The dispatching prompt names the file, its scope, and its inputs. Everything below
applies to every spec file.

## Read first, in this order

1. `docs/decisions/decision-log.md` - every settled decision. The spec must agree
   with it. Decisions are binding; you may not change or reinterpret one.
2. `docs/specs/00-master-spec.md` - shared definitions: principles, glossary,
   identifiers, tiers, capability switches, model roles, the evidence package,
   job / error / telemetry contracts, configuration roots, the tool catalog.
3. `docs/specs/README.md` - the file list, prefixes and how files relate.
4. `docs/README.md` - documentation conventions.
5. The research files and already-written spec files named in your dispatching
   prompt.

## What to produce

One markdown file at the path you were given. Nothing else: do not edit any other
file, do not create extra files.

### Required structure

1. A title line `# NN - <subsystem name>`.
2. A header table with: Status (`draft` for a new file; leave an existing file's
   status alone unless the dispatching prompt says otherwise), Last changed
   (`<today's date> (CH-NNN)`, with the CH number the dispatching prompt gives, or
   else the number after the last row of `docs/changes.md`), Implements decisions
   (the decision IDs this file implements), Requirement prefix, Depends on (other
   spec files).
3. A short purpose section: what this subsystem does, in a few sentences.
4. The body: design and requirements for the subsystem.
5. A closing section "Open points" listing anything you could not settle from the
   inputs, numbered. Leave it saying "None." if there are none. Never hide an open
   point in the body.

### Revising a file in place

A spec is a living document: it says what is true now. History goes to
`docs/changes.md`, which you do not edit.

- Rewrite the text to the current truth. Never add a dated "update", an addendum,
  an "as amended" note, a "Settled ... the question as it stood" paragraph, or a
  history inside a requirement ("accepted at review R7 on ...").
- Where a reader needs to know why, end the sentence or row with `(CH-NNN)`, or
  `(D-NNN)` when a decision is the reason. No dates, reviewer names or narrative.
- **Open points.** When one is settled, put its answer in the body (requirements or
  design) and remove the point. The others keep their numbers; a removed number is
  never reused, and a gap is normal. If this file cites the removed point, cite the
  requirement or section that now holds the answer instead.
- A requirement that moves to the section of its topic keeps its ID.

### Requirements

- Every testable statement of behaviour is a requirement with an ID: the file's
  prefix plus a three-digit number, for example `ING-012`. Number in steps so
  related requirements sit together and there is room to insert (for example
  001-009 for one topic, 010-019 for the next). Never reuse an ID.
- Write each requirement so a test could confirm it. "The system should be fast"
  is not a requirement; "a sync of an unchanged corpus makes no LLM calls" is.
- Put requirements in tables with columns `ID` and `Requirement` where that reads
  well.

### Thresholds and numbers

- Mark every threshold or default number `[LIT]` if a cited source or a
  measurement in `docs/research/` supports it, and say which. Mark it `[CAL]` if
  it is a starting value to calibrate per corpus. There is no third option.
- Cite research as `(research NN, section X)`. Do not copy long passages from the
  research; state the conclusion and cite.

### Consistency rules

- Use the master spec's terms, identifier forms, switch names, role names, tool
  names and configuration roots exactly. Do not invent synonyms.
- Do not redefine anything the master spec defines. Add detail; refer back.
- When your subsystem needs something from another subsystem, state the need as an
  interface ("this subsystem calls X with ...; spec NN defines X") and do not
  specify the other subsystem's internals.
- Configuration keys you introduce go under the roots in master spec section 10.
  List every key you introduce in one table: key, type, default, meaning. Spec 12
  compiles these.
- Tools your file owns (master spec section 11) get a behavioural description:
  what the tool does, its inputs and outputs in prose or a small table, its error
  cases. Spec 10 turns these into exact schemas, so do not write JSON Schema here.

### Level of detail

The spec must be detailed enough to turn into an implementation plan without
further design work. That means: data structures with their fields; algorithms as
numbered steps or short pseudocode; defaults for every setting; failure behaviour;
what is logged. It does not mean implementation code.

Aim for 250 to 450 lines. If the subsystem needs more, prefer tighter tables over
longer prose. Small, readable files are an explicit goal.

## Writing style

- Plain, direct language. Short sentences. Define a term once, then use it.
- Say what happens, not what "may" or "could" happen, unless it is truly optional.
- Tables for anything with more than two parallel items. Prose for reasoning.
- No filler, no restating the question, no marketing language.
- No placeholders: no "TBD", "TODO", "to be defined", "etc." in place of content.
  If you cannot settle something, put it in "Open points".
- Feature names are descriptive. Refer to published methods by name only as
  citations, for example "(as in HippoRAG 2)".

## Working rules

- Documents only. The shell is for the read-only checks: `uv run python tools/spec_check.py`, `uv run python tools/doc_check.py decisions` and `open-items`, `uv run python tools/trace_check.py --milestone <M> --report-only`, `uv run pytest -q tests/docs tests/tools tests/model tests/config tests/test_milestone_scope.py`, and `git diff`, `git log`, `git show` and `grep`. Print each exit code. No other command: no installs, downloads, benchmarks or other code, no file changes through the shell, and no git command that writes (CH-011). Run them before your final message and
  report the results. You may use web search only to check a specific fact a requirement
  depends on, and you should rarely need to.
- If the decision log and the master spec appear to disagree, follow the decision
  log, write the file accordingly, and report the disagreement in your final
  message.
- If a decision seems wrong or unworkable, implement it as written and say so in
  "Open points" and in your final message. Do not silently deviate.

## Final message

Reply with at most 250 words:

- The file you wrote and its line count.
- The number of requirements.
- Any disagreement you found between inputs.
- Every item in "Open points".
- Any definition you needed that the master spec lacks, so it can be added there.
- The CH row you propose for `docs/changes.md`: files, what changed (for a settled
  open point, the question and its answer), and why.
- Every other file you found that cites an open point you removed, so the
  coordinator can update it.
