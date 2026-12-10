# Spec review: RDM-225 clause (2), suites of the documents-only job

Reviewer: spec-reviewer. Date: 2026-12-09.
File: `docs/specs/16-roadmap.md`, requirement RDM-225 (2), changed in `14c4ae5` (CH-034).
Question: does the edit stay inside D-112 so that spec 16 stays `approved`, does it agree
with the master spec, RDM-222 and the rest of spec 16, and is it clear and testable.

Checks run (exit codes): `uv run python tools/spec_check.py` 0; `uv run python
tools/doc_check.py decisions` 0; `uv run pytest --suite docs --suite config --suite pipeline`
0 (908 passed, 11 s); `uv run pytest --serial --suite docs --suite config --suite pipeline`
0 (2 passed, 2104 deselected).

## What changed

Clause (2) read "run one Linux job with lint, the `docs` suite, the spec check, ...". It now
reads "the `docs`, `config` and `pipeline` suites (tests in the last two parse spec tables)".
`docs.yml` line 64 runs `uv run pytest --suite docs --suite config --suite pipeline`;
`tests/tools/test_ci_workflow.py` pins that line (`DOCS_SUITES`, line 72) and the
snapshot hash of RDM-225 follows the clause.

## Verdict on the question

The edit stays inside D-112 and may keep spec 16 `approved`, once the must-fix below is
done.

- D-112 (5): "one short Linux job when only documents change". It names no suites and no
  steps; it fixes the trigger (the documents list, unchanged in RDM-225) and the size
  ("short"). Adding two suites to the job's content clarifies an unspecified detail. The
  measured cost is small (908 tests, 11 s here), so "short" holds.
- D-112 (3): every test is in exactly one of six suites, and the inner loop runs its own
  suites. Nothing in the edit conflicts. The three names are the ones in D-112 (3).
- D-112 (1), (2), (4), (6), (7): not touched.
- RDM-222: `docs`, `config`, `pipeline` are three of its six names, spelled the same; the
  `--suite` flag may be repeated, as the workflow does.
- Master spec: states nothing about the CI job or the suite names. No term, identifier,
  switch name or tool name is touched. No conflict.
- Rest of spec 16: no other clause names the documents-only job's content. Section 2
  (line 39) and the I1 delivery line (line 73) cite RDM-222 to RDM-227 as a range and are
  unaffected. RDM-223 is addressed under S1.
- Fact behind the clause, checked: tests under `tests/config` (`test_keys.py`,
  `test_keys_m1.py`, `test_process.py`, `test_registry.py`) and `tests/model`
  (`test_data.py`, `test_errors.py`; `tests/model` is in `pipeline`) import
  `tests/support/spec_tables.py` and parse spec tables. `tests/storage`, `tests/api`,
  `tests/cli`, `tests/plugin`, `tests/ingest`, `tests/tiers` and `tests/platform` do not
  read spec files (grep for `spec_tables`, `specs/`, `.md` in them finds only fixture
  strings and AST walks over code). So naming `config` and `pipeline` is complete today.

## Findings

### Must fix

**M1. Header "Last changed" is stale.** `docs/specs/16-roadmap.md` line 6 reads
`2026-12-06 (CH-015)`. The file was changed on 2026-12-09 by CH-034 (`docs/changes.md`
line 58, which lists this file). Item 8 of the review rules and the spec-writer brief
(`docs/prompts/agent-spec-writer.md`, line 28) require the header to name the latest
change. Fix: set the row to `2026-12-09 (CH-034)`. This changes no requirement, so it needs
no new snapshot hash, but run `uv run pytest --suite docs` after it.

### Should fix

**S1. Clause (2) is silent on the serial pass.** RDM-223: `uv run pytest --suite ...` runs
only tests not marked `serial`; `--serial` runs the others; "a requirement's test counts as
passing (RDM-100) only when both runs pass". `docs.yml` runs the parallel form only. Two
tests in the three suites are marked `serial` and never run by the documents-only job:
`tests/test_completion.py` (suite `docs`) and a test in `tests/config/test_resolver.py`
(line 221, a wall-clock bound, not a spec reader). Clause (1) says "the parallel run, the
serial pass" for code pushes; clause (2) does not say either way. A reader cannot tell if
the omission is intended. Fix: add the choice to the clause, for example "the `docs`,
`config` and `pipeline` suites in the parallel run only (no serial pass)", and, if the
omission is accepted, name it as the reason the job stays short. If not accepted, add
`uv run pytest --serial --suite docs --suite config --suite pipeline` (1.7 s here) to the
job and to `DOCS_SUITES` in the test.

**S2. The rationale is a positional, perishable fact in a requirement.** "(tests in the
last two parse spec tables)" depends on the order in the same sentence and on what the
tests do today. A test added to `tests/storage` or `tests/api` that reads a spec table
makes the clause wrong while it still reads as passing. The rule is better stated as a
requirement with a check. Fix, either: (a) reword to "the suites that hold tests which
read the specs: `docs`, `config` and `pipeline`" and keep the list pinned by the workflow
test; or (b) add to `tests/docs` a scan that fails when a test file outside these three
suites imports `tests/support/spec_tables.py` or reads a path under `docs/specs/`. The
scan is the only form that keeps the claim true; as a coordinator-level choice (a) is
enough if (b) is booked with an ID. The review U5 report already shows the cost of a stale
claim: a spec edit passed the job and broke a test on the next code push.

**S3. Growth of the `pipeline` suite is not bounded.** D-112 (5) says "short". The
`pipeline` suite holds `tests/ingest`, `tests/tiers`, `tests/model` and `tests/platform`;
the ingestion tests of M1 phase P2 and later land in it. The job has the 30 min limit of
clause (4) and nothing else. RDM-224 (2) caps a single test at 2 s, not the suite. Fix:
say who watches it: either a limit for the job in clause (4)'s style (for example
"the documents-only job takes at most 5 min `[CAL]`", checked from the `close-phase` budget
report, RDM-224), or a line in `close-phase` to reconsider the job's suites when the job
exceeds a stated time. Without this, the clause is true now and silently unshort later.

### Nits

**N1.** `.github/workflows/docs.yml` still names the job "documents (lint, docs suite,
spec, decisions, trace)" (line 37) and the step "Docs suite" (line 63), though it now runs
three suites. Rename the job `documents (lint, docs, config and pipeline suites, spec,
decisions, trace)` and the step `Spec-reading suites`. The workflow test pins the
command line, not the names, so no test changes.

**N2.** `docs/prompts/test-and-ci-audit-2026-12.md` line 209 still says "lint, `docs`
suite, ...". It is an input record behind D-112 and stays as it is; no action, noted so
nobody "fixes" it.

**N3.** The working agreement says "the owner is told" for a spec change that stays
`approved`. CH-034 does not say so. The coordinator tells the owner when it hands back this
report; no file change is needed.

**N4.** The requirement is testable as written: a test reads `docs.yml` and checks the
exact command line (`DOCS_SUITES`). The clause itself does not state the command form
(`--suite` repeated); RDM-222 does, so this is complete.

## Result

Not ready: 1 must-fix finding (M1, the header). Three should-fix findings (S1 to S3) and
four nits. On the question put: the clause stays inside D-112 (3) and (5) and agrees with
the master spec and RDM-222, so no decision change and no `in review` status is needed.

## Audit

| Finding | Outcome | Reason |
|---|---|---|
| M1 | Fixed (CH-037) | Header reads `2026-12-09 (CH-037)` |
| S1 | Fixed (CH-037) | `docs.yml` adds the serial pass of the same suites (2 tests, about 1.4 s); the checker requires it, with a planted copy without it (red: 53 failed before the workflow edit) |
| S2 | Fixed (CH-037) | The clause reads "the suites whose tests read the specification (`docs`, `config` and `pipeline`)", with no positional remark |
| S3 | Accepted, no change | Every job has the 30 min limit of RDM-225 (4); the job's time shows in each run and in the suite-time trend `close-phase` records |
| Nits | Job and step names now name the suites; the audit prompt is a record and stays; CH-037 says the owner is told | |

No must-fix finding is left; spec 16 stays `approved` under the 2026-12-05 working agreement.
