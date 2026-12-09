# M1 I1 U5 review: CI and process (Tasks 14 and 15)

Unit: Tasks 14 and 15 of `docs/plans/2026-12-06-m1-i1-test-ci-foundation.md`, commits dc42e4f
(`.github/workflows/ci.yml`, `.github/workflows/docs.yml`, `tests/tools/test_ci_workflow.py`) and
8095323 (process documents, CH-030 to CH-033); diff against 99e0103. Reports:
`docs/plans/reports/m1-i1-task-14.md`, `docs/plans/reports/m1-i1-task-15.md`.

Method: probes ran in scratch worktrees at dc42e4f and 99e0103 (removed afterwards); extra planted
copies of the workflows were run through the test module's checkers from a script outside the
tree. Counts: 0 must-fix, 4 should-fix, 4 nit.

## Findings

### U5-F1 (should-fix): a spec-only push runs only the `docs` suite, but `config` and `pipeline` tests parse spec tables

- Requirement: RDM-225 (2), D-112 (5); `.claude/rules/testing.md:94-97` ("A spec edit runs the
  `docs`, `config` and `pipeline` suites first, since tests there parse spec tables"); plan Task 15
  (the spec agents' command gains `config` and `pipeline` for the same reason).
- Where: `.github/workflows/docs.yml:62`; `ci.yml:7-16` (`docs/**` ignored).
- Scenario: a push or pull request that edits only `docs/specs/*.md` runs `docs.yml` alone. Tests
  under `tests/config` (`test_keys.py`, `test_keys_m1.py`, `test_process.py`, `test_registry.py`,
  `test_corpus_layer.py`) and `tests/model` (`test_ids.py`, `test_errors.py`, `test_data.py`) read
  spec tables and are never run. The spec push shows green; the red appears on the next code push
  and is blamed on an unrelated change.
- Evidence (verified): in a worktree at dc42e4f, row `job_id` of master spec section 5 changed
  from `` `job_` + UUIDv7 `` to `` `job_` + 16 hex ``. Every `docs.yml` gate exits 0: `ruff check`,
  `uv run pytest --suite docs` (549 passed), `spec_check.py`, `doc_check.py decisions`,
  `trace_check.py --milestone M0`. `uv run pytest --suite pipeline`: 1 failed
  (`tests/model/test_ids.py::test_identifier_forms_match_master__DAT_001`). The workflow follows
  RDM-225 (2) as written; the gap is in the requirement's suite list.
- Suggested fix: change RDM-225 (2) to "the `docs`, `config` and `pipeline` suites" (D-112 (5)
  asks only for "one short Linux job"; the three suites ran in 7.6 s here), and `docs.yml` and
  `DOCS_JOB_RUNS` to `uv run pytest --suite docs --suite config --suite pipeline`. The spec edit
  goes through a spec-reviewer pass.

### U5-F2 (should-fix): clause (7) is checked for two named files, not for every workflow in `.github/workflows/`

- Requirement: RDM-225 (7) ("The workflows in `.github/workflows/` ... set the token's
  `permissions` to read-only by default, pin each action by commit hash, and never use
  `pull_request_target`").
- Where: `tests/tools/test_ci_workflow.py:22-23` (only `WORKFLOW` and `DOCS_WORKFLOW` are read).
- Scenario: a later change adds `.github/workflows/release.yml` (or `ci.yaml`) with
  `pull_request_target`, `permissions: write-all`, `actions/checkout@v4` and
  `${{ github.event.pull_request.head.ref }}` in `with:`. No test fails.
- Evidence (verified): that file planted in a worktree at dc42e4f:
  `uv run pytest tests/tools/test_ci_workflow.py tests/tools/test_supply_chain_strict.py`
  201 passed, exit 0; `uv run pytest --suite docs` 549 passed, exit 0.
- Suggested fix: a test that lists `.github/workflows/*` and fails on any file other than
  `ci.yml` and `docs.yml` (adding a workflow is then a deliberate edit of the test), or that runs
  the clause (7) checks over every file found.

### U5-F3 (should-fix): the close rule asks for the full matrix on a closing commit that never triggers it

- Requirement: D-112 (5); decision-log working agreement (`docs/decisions/decision-log.md:172-175`,
  "a phase or milestone close needs the full matrix green on its closing commit"); RDM-225 (1), (2).
- Where: `.claude/skills/close-phase/SKILL.md:45-47` (check 4) and `:137-139` (step 6.2: push,
  then read the matrix on that commit); `ci.yml:7-16`.
- Scenario: a close commits lessons, status lines, the kickoff and CH rows, all documents. The
  code was pushed at the phase's last check-in, so the close's push changes only documents:
  `ci.yml` is skipped and only `docs.yml` runs. Step 6.2 then finds no matrix result on the
  closing commit, and check 4 cannot be met. The order is also reversed: check 4 is in section 1,
  before the commit and push of section 6, and "A failing check ... the close stops there".
- Evidence (verified by reasoning): `ci.yml` has `paths-ignore: docs/**, .claude/**, *.md` on
  both events. GitHub skips a workflow when every changed path matches `paths-ignore`. The skill
  says nothing about starting the matrix by hand. This plan's Task 16 does start it by hand, but
  later closes follow the skill.
- Suggested fix: in `close-phase`, read check 4 after the push of step 6. If `ci.yml` did not run
  on the closing commit, start it by hand (`workflow_dispatch`) and wait for its result. Or define
  the closing commit as the last commit that changed code, with `docs.yml` green on the head.

### U5-F4 (should-fix): `testing.md` and `implementer.md` still give the old test-run practice

- Requirement: D-112 (4) (the implementer runs the full suite on Python 3.13 before hand-back;
  the coordinator runs it once per wave; 3.12 and the serial pass run at each review unit and
  check-in).
- Where: `.claude/rules/testing.md:38` ("Run both before calling a task done: `uv run pytest`
  and `uv run --isolated --python 3.12 pytest`"); `.claude/agents/implementer.md:42-43` ("the
  coordinator runs the whole suite before each commit").
- Scenario: an implementer reads both its agent file ("on Python 3.13, not 3.12") and
  `testing.md` (both Pythons before done). The instructions contradict each other, and the
  `testing.md` one is the cost D-112 removed. The implementer line also contradicts
  `start-milestone` 5.2 ("one parallel full run ... not one per task").
- Evidence (verified): the lines as quoted, at HEAD. Task 15's checklist names `testing.md` but
  only added text; the trap row was not edited.
- Suggested fix: change the trap row's action to "CI runs both; the coordinator runs 3.12 at each
  review unit and check-in (D-112)", and the implementer's parenthesis to "the coordinator runs
  the full suite once per wave".

### U5-F5 (nit): CI's trace check covers M0 only, though P1 is closed and its phase trace passes

- Requirement: RDM-100, RDM-105; plan Global constraints ("The trace check of M0 and M1 P1 stays
  `untested: 0` after every task").
- Where: `ci.yml:135`, `docs.yml:72`.
- Scenario: a later phase renames or deletes the only test that names a P1 requirement. CI stays
  green; the loss shows only at M1's close.
- Evidence (verified): `uv run python tools/trace_check.py --milestone M1 --phase P1 --phase-map
  docs/plans/2026-11-29-m1-phases.md` prints `untested: 0` at HEAD, so the step would pass today.
  The Task 14 report (deviation 5) leaves the scope to the milestone close.
- Suggested fix: add the P1 phase trace to the supply-chain and docs jobs, and the I1 phase trace
  when I1 closes. Each later closed phase follows.

### U5-F6 (nit): a hand start and a push on the same ref cancel each other

- Requirement: RDM-225 (3) ("cancel a run still in progress on the same branch when a newer push
  arrives"), (5).
- Where: `ci.yml:22-24` (`group: ${{ github.workflow }}-${{ github.ref }}`).
- Scenario: Task 16 pushes C4, then starts the matrix by hand twice. A hand start on `main` while
  the push run is still going gets the group `CI-refs/heads/main` and cancels the push run.
  Starting the second hand run early likewise cancels the first. The clause asks for cancelling
  only on a newer push.
- Evidence (verified by reasoning): `github.ref` is `refs/heads/main` for both `push` and
  `workflow_dispatch` on `main`; the group string is identical.
- Suggested fix: add `${{ github.event_name }}` to the group (and to `CONCURRENCY` in the test),
  or have Task 16 start each hand run only after the previous run ends.

### U5-F7 (nit, unverified): GitHub may skip `ci.yml` on a very large check-in push

- Requirement: RDM-225 (1).
- Where: `ci.yml:7-16`.
- Scenario: GitHub's documentation says path filters are evaluated against at most the first 300
  changed files of the diff. A check-in push touching more than 300 files whose first 300 are
  documents might skip `ci.yml` although code changed. Check-in pushes so far touched 51, 85 and
  109 files, but D-112 (6) batches a whole segment into one push.
- Evidence: not confirmed. Neither the ordering of the files GitHub evaluates nor the behaviour
  under `paths-ignore` (as opposed to `paths`) has been tested here.
- To settle it: the GitHub documentation for `paths-ignore` with diffs over 300 files, or a hosted
  test push. Mitigation either way: at each check-in, confirm that `ci.yml` ran on the pushed head
  (the same step U5-F3 adds to the close).

### U5-F8 (nit): the roadmap-text test cannot see the document definition widen

- Requirement: RDM-225 (definition of "documents").
- Where: `tests/tools/test_ci_workflow.py:456-464`.
- Scenario: RDM-225 is edited to "... and the Markdown files at the top of the repository, and
  `NOTICE`". The substring the test looks for is still present, and the second assertion compares
  the constant with itself. The test passes, and the workflows no longer match the spec, although
  the docstring says they "cannot drift apart unseen".
- Evidence (verified by reasoning): the first assertion is a substring check and the second
  compares `DOCUMENTS` with a literal of the same value.
- Suggested fix: match the whole definition sentence, up to "any other file is code", exactly.

## Checked and sound

- RDM-225 clause by clause in both workflows. (1): `paths-ignore` on push and pull_request; a
  3 by 2 matrix with lint, format, licence scan, parallel run, serial pass and probes at `-n 0`;
  the supply-chain and trace job. (2): one `ubuntu-latest` job with lint, `--suite docs`,
  `spec_check`, `doc_check decisions` and the trace check. (3): `cancel-in-progress: true`, and
  the group includes the workflow, so `docs.yml` and `ci.yml` never cancel each other. (4): 30
  min on all three jobs. (5): `workflow_dispatch` on `ci.yml`, unfiltered. (6): setup-uv cache
  keyed on `uv.lock` in all three jobs. (7): top-level `permissions: contents: read`; no job may
  carry `permissions` (`JOB_KEYS`); every `uses:` has a 40-hex SHA; no `pull_request_target`.
- Path globs: `"*.md"` matches only top-level Markdown (GitHub's `*` does not cross `/`), so
  `tests/**/*.md` fixtures, `pyproject.toml`, `uv.lock`, `LICENSE`, `.github/**` and `src/**`
  count as code and run the full matrix. The two lists are identical, and the test enforces that.
- No untrusted expression in any `run:`. The only interpolations are `${{ matrix.python }}`
  (static) and the job name. No `github.event.*` and no head ref.
- setup-uv at `68559e99cc807c1eb7e9238fd43a15bba460eec2`: its `action.yml` (read with `gh api`)
  declares `enable-cache` (default `auto`) and `cache-dependency-glob`, so both inputs exist. The
  Task 14 report's open item on this is answered.
- Budget step: `tools/test_budget.py` takes several files and applies `--total-limit` to the
  first one's wall time (the parallel run). The serial pass writes `junit-serial.xml`, and an empty
  selection exits 0 and still writes it. The step's `if` is exact and runs only on Linux 3.13. The
  default `success()` skips it when a test step fails, which is correct.
- The test's strength: the red run reproduced at 99e0103 (74 failed, 44 passed, as the report
  says). Ten further planted copies were all refused: `branches-ignore` added, `head_ref` group,
  an expression for `cancel-in-progress`, the budget step moved before the tests, a `!docs/specs/**`
  negation, a second docs job, an extra `--suite`, `cache-python` on setup-uv, `if: always()` on
  the budget step, and a step-level `timeout-minutes`. The YAML-subset parser fails closed on block
  scalars, multi-line plain or quoted scalars, anchors and document markers, all of which report
  "cannot be read".
- `docs.yml` leaves out the `serial` tests of the docs suite. The only one
  (`test_every_test_is_in_exactly_one_suite__RDM_222`) reads the test tree, not documents, so a
  documents-only change cannot break it.
- Requested runs: `uv run pytest tests/tools/test_ci_workflow.py tests/tools/test_supply_chain_strict.py`
  201 passed, exit 0; `uv run pytest --suite docs` 549 passed, exit 0.
- Task 15 commands, each run with a narrow selection and exit 0: `uv run pytest -n 0 <file>::<test>`,
  `uv run pytest -q --suite docs --suite config --suite pipeline` (880 passed),
  `uv run pytest --serial --suite docs --collect-only`, `uv run --isolated --python 3.12 pytest
  tests/tools/test_ci_workflow.py`, `trace_check.py --milestone M0 --report-only`.
- Task 15 checklist: every item is done. The deviation of editing `.claude/agents/implementer.md`
  and `code-reviewer.md` is sound: neither `docs/prompts/agent-implementer.md` nor a code-reviewer
  brief exists, and only the plan and a record cite them. The memory entry was narrowed by the
  coordinator, not removed. That is sound: CLAUDE.md rule 9 does not name the remotes the entry
  keeps. Removing `docs/reference/` is correct, since the directory does not exist and no living
  document cites it.
- In-place rule: no dated note, addendum or history in the changed living documents. The working
  agreement's "From 2026-12-06 (owner)" follows the list's own form (every item carries its
  start date and source), and the list is living (CH-001). No decision entry was edited (the
  log's diff touches lines 172-175 only). The changes have one CH row per group: CH-030 for
  CLAUDE.md, the rules, WORKFLOW.md and docs/README.md; CH-031 for the agents and briefs; CH-032
  for the skills; CH-033 for the log. The WORKFLOW.md renumbering breaks no citation (grep).
- The documents agree with D-111 to D-113 where not listed above: rule 3 (D-112 (7)), rule 9
  (pushes at check-ins by the coordinator only, noreply address read from git configuration),
  the start-milestone cadence, close-phase's `--serial` and budget report, the plan-reviewer row,
  and the code-reviewer "test value" and "test cost" bullets.
- Privacy: no local user path, email address or personal name in any added line of the diff
  (grep for `/Users/`, `/home/`, `C:\Users`, address patterns and the account name).

## Audit

| Finding | Outcome | Reason |
|---|---|---|
| U5-F1 | Fix now (FB-U5) | Confirmed: a spec-only push skips the `config` and `pipeline` suites that read spec tables. D-112 (5) asks only for "one short Linux job", so naming the three suites in RDM-225 (2) stays inside the decision; spec edit with a CH row, committed with the workflow and test |
| U5-F2 | Fix now (FB-U5) | Confirmed: clause (7) must hold for every workflow file, not just the two named |
| U5-F3 | Fix now (FB-U5) | Confirmed: a documents-only closing push skips `ci.yml`; `close-phase` starts it by hand whenever it did not run on the closing commit |
| U5-F4 | Fix now (FB-U5) | Confirmed: two lines contradict D-112 (4) |
| U5-F5 | Accepted, no change | The phase trace checks run at every `close-phase`; a per-phase trace in the workflows would need editing at every phase. M0's trace in CI guards the finished milestone |
| U5-F6 | Fix now (FB-U5) | Task 16 starts the matrix by hand on `main`; adding the event name to the group keeps a hand start and a push from cancelling each other |
| U5-F7 | Covered by U5-F3's fix | The hand start applies whenever `ci.yml` did not run on the closing commit, whatever the reason |
| U5-F8 | Accepted, no change | The test guards the list against today's roadmap text; a change to RDM-225's document kinds edits both files under review |

## Re-review (FB-U5)

Scope: commit `14c4ae5` against `45d30b0`, report `docs/plans/reports/m1-i1-fb-u5.md`. Requested
runs: `uv run pytest tests/tools/test_ci_workflow.py tests/tools/test_supply_chain_strict.py`
227 passed, exit 0; `uv run pytest --suite docs --suite config --suite pipeline` 906 passed,
exit 0 (8 s, so the job stays short).

### Per finding

| Finding | Outcome | Evidence |
|---|---|---|
| U5-F1 | Fixed | `docs.yml:64` runs `uv run pytest --suite docs --suite config --suite pipeline`; `DOCS_SUITES` is the checker's expected line. Planted fault in a scratch worktree at the commit: `docs.yml` reduced to `--suite docs` gives 50 failed in `tests/tools/test_ci_workflow.py` (real file unsound, plus the planted-copy cases). |
| U5-F2 | Fixed | `workflow_dir_problems` checks every `*.yml` and `*.yaml`. Planted fault: the glob narrowed to `ci.yml` and `docs.yml` gives 20 failed (all ten third-workflow faults, both extensions). Also tried: list-form `on` ignored, 2 failed; `_read_only` accepting any value, 4 failed; `*.yaml` dropped from the glob, 10 failed. One guard is untested (U5B-F1). |
| U5-F3 | Fixed | `close-phase` check 4 is read after the closing push (section 6 step 2), and `ci.yml` is started by hand with `gh workflow run ci.yml --ref main` when `gh run list --workflow ci.yml --commit <sha>` shows no run. Step 1 and step 2 agree; the `workflow_dispatch` event has its own concurrency group (U5-F6), so the hand start is not cancelled by a push. No test applies (a process document). |
| U5-F4 | Fixed | `testing.md` trap row and `implementer.md` now match D-112 (4). A grep of `.claude`, `CLAUDE.md`, `WORKFLOW.md`, `docs/README.md` and the agent briefs finds no remaining "run both versions before done" text. |
| U5-F6 | Fixed | The group is `${{ github.workflow }}-${{ github.ref }}-${{ github.event_name }}` in both files. Planted fault: the event name removed from `ci.yml` alone fails `test_ci_runs_locked_install_and_supply_chain_gates__RDM_104` and the new "ci group without the event name" case; the docs case covers `docs.yml`. |

Nothing the fixes changed is broken: the two named workflows keep their full checkers, and
the real directory passes (`test_the_workflows_directory_holds_only_checked_files__RDM_225`).

### Spec and document check

- RDM-225 (2) names the `docs`, `config` and `pipeline` suites. D-112 (5) says "one short
  Linux job" and names no suites, so the edit stays inside the decision. The master spec
  states nothing about the docs job. RDM-222 defines the three suites; the clause matches its
  names. `WORKFLOW.md:96` and `CLAUDE.md:63` say "one short Linux job" and need no change.
  `testing.md:94-97` already said a spec edit runs the three suites; the plan's Task 14, the
  workflow, the checker and `close-phase` section 6 now agree with the clause.
- `tests/docs/roadmap_snapshot.json`: the diff is one line, the RDM-225 hash; every other hash
  is unchanged. The docs suite (RDM-201) passes on it.
- CH-034 and CH-035 are added at the end, in order, with dates, files, change and reason; they
  name the review findings. The living documents were edited in place (`.claude/rules/plans.md`:
  no dated note or history inline). One remark: CH-036 was added after this commit and is not
  part of this review.

### New findings

| ID | Severity | Status | Where | Finding |
|---|---|---|---|---|
| U5B-F1 | nit | verified | `tests/tools/test_ci_workflow.py` (`token_rule_problems`, the `job["uses"]` line) | A job-level `uses:` (a reusable workflow) is collected for the pin check, but no planted case covers it. With that line replaced by `uses = []` all 144 tests still pass. A third workflow calling `uses: owner/repo/.github/workflows/x.yml@v1` at job level is therefore refused only by code no test pins. Add a fault "job-level uses tag-pinned" to `_third_faults`. |
| U5B-F2 | nit | verified | `docs/specs/16-roadmap.md` RDM-225 (2); decision log, working agreement of 2026-12-05 | The edit adds content to a requirement of an approved spec, and the agreement asks for a `spec-reviewer` pass with no must-fix finding left (wording-only edits are exempt; this is not). The report says no pass was run. This re-review read the clause against D-112 (5), RDM-222 and the other documents (above) and found no conflict, but it is not a `spec-reviewer` run; the coordinator should run one or record that this check stands in, and tell the owner. |
| U5B-F3 | nit | verified | `.github/workflows/docs.yml:37`; `.claude/agents/implementer.md:42` | The job name still reads "documents (lint, docs suite, spec, decisions, trace)" though it runs three suites. `implementer.md` line 42 is now over 100 characters (the edit joined two lines); the file wraps at about 90. Neither is tested. |

## Audit (re-review)

| Finding | Outcome | Reason |
|---|---|---|
| U5B-F1 | Fixed directly | Planted third-file case "unpinned reusable workflow" (a job-level `uses:` on a branch); it fails on the mutant that ignores job-level `uses:` (2 failed), passes on the checker |
| U5B-F2 | Fixed | A `spec-reviewer` pass on RDM-225 (2) runs under the 2026-12-05 working agreement; the owner is told its result |
| U5B-F3 | Fixed directly | `docs.yml` job name names the three suites; the long line in `implementer.md` split |

U5 closes when the spec review of RDM-225 (2) has no must-fix finding.
