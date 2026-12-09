# M1 I1 FB-U5: fix batch for review U5 (CI and process)

Review: `docs/plans/reviews/m1-i1-u5-ci-process.md`. Fixed: U5-F1, F2, F3, F4, F6. Accepted by
the coordinator and not fixed: U5-F5, F7 (covered by F3), F8.

## Per finding

| Finding | Change | Red run | Planted copy |
|---|---|---|---|
| U5-F1 | `docs/specs/16-roadmap.md` RDM-225 (2): the job runs the `docs`, `config` and `pipeline` suites. `.github/workflows/docs.yml` runs `uv run pytest --suite docs --suite config --suite pipeline` (flag form from `tests/suite_options.py`: `--suite` is repeatable). `DOCS_SUITES` and `DOCS_JOB_RUNS` in `tests/tools/test_ci_workflow.py`. Plan Task 14 step 1 and `close-phase` section 6 step 1 name the same suites. `tests/docs/roadmap_snapshot.json`: the RDM-225 hash follows the clause (RDM-201 checks it; run `PYTHONPATH=. uv run python tests/docs/test_roadmap_rules.py --update-snapshot`) | Checker and planted copies edited first, workflows unchanged: `tests/tools/test_ci_workflow.py` 99 failed, 45 passed. Example: the real `docs.yml` ran `uv run pytest --suite docs`, so every docs case failed its "unplanted workflow must be sound" assertion. After the spec edit and before the snapshot update `tests/docs/test_roadmap_rules.py::test_user_can_and_exit_criteria_match_snapshot__RDM_201` failed, as it must | Cases "docs without the docs suite", "docs without the config suite", "docs without the pipeline suite", "docs runs every suite" in `_CLAUSES`; each must name the missing flag |
| U5-F2 | `token_rule_problems` and `workflow_dir_problems` in the test module: for every `*.yml` and `*.yaml` in `.github/workflows/`, top-level `permissions` present and read-only, every job's `permissions` read-only, every `uses:` (step or job) pinned by a 40-hex hash, no `pull_request_target` (mapping, list or scalar `on`), unreadable file refused. `ci.yml` and `docs.yml` still get their full checkers | `test_a_third_workflow_with_a_token_fault_is_refused__RDM_225`: 20 failed (10 faults x `yml`, `yaml`) with the old `workflow_dir_problems` that read the two named files only: `AssertionError: ('unpinned action', [])`, the problem list empty for the planted file. This run was taken after the workflows were updated, so the failure is the behaviour alone | The ten faults: `pull_request_target` as mapping and as flow list, no permissions, `write-all`, `contents: write`, a job widening to `contents: write` and to `write-all`, tag-pinned action, short hash, unreadable file. Each asserts the file name and a fragment in the problem. `test_the_workflows_directory_holds_only_checked_files__RDM_225` runs the real directory |
| U5-F3 | `.claude/skills/close-phase/SKILL.md` check 4 is read after the closing push (section 6 step 2); when `ci.yml` did not run on the closing commit (`gh run list --workflow ci.yml --commit <sha>` empty: documents-only push, or a path filter over 300 files, which also covers U5-F7) the coordinator starts it with `gh workflow run ci.yml --ref main`, confirms the run is on the closing commit and waits. The decision log's working agreement states no order, so it is unchanged | No test applies (a process document) | none |
| U5-F4 | `.claude/rules/testing.md` trap row: "CI runs both; an implementer runs 3.13 before hand-back, and the coordinator runs 3.12 and the serial pass at each review unit and check-in (D-112)". `.claude/agents/implementer.md`: "the coordinator runs the full suite once per wave" | No test applies | none |
| U5-F6 | Group in both workflows is `${{ github.workflow }}-${{ github.ref }}-${{ github.event_name }}`; `CONCURRENCY` and `_GROUP` in the test; comment added in both files; plan Task 14 says "per workflow, branch and event" | Part of the 99 failures above: the old group string no longer matched `CONCURRENCY` | New cases "ci group without the event name" and "docs group without the event name" |

The red runs are not mutants of `src/`: nothing in `src/` changed. The tests are the checkers
of a workflow file, and the real old file and the planted files are the faults.

## Files changed

`docs/specs/16-roadmap.md`, `tests/docs/roadmap_snapshot.json`, `.github/workflows/ci.yml`,
`.github/workflows/docs.yml`, `tests/tools/test_ci_workflow.py`,
`docs/plans/2026-12-06-m1-i1-test-ci-foundation.md`, `.claude/skills/close-phase/SKILL.md`,
`.claude/rules/testing.md`, `.claude/agents/implementer.md`, `docs/changes.md`
(CH-034, CH-035), this report.

## Requirements covered by passing tests

RDM-225 (2), (3), (7) (`tests/tools/test_ci_workflow.py`); RDM-201 (snapshot, regenerated).

## Commands and results

| Command | Result |
|---|---|
| `uv run ruff check`; `uv run ruff format --check` | exit 0 |
| `uv run pytest` (3.13) | 2094 passed, exit 0 |
| `uv run pytest --serial` (3.13) | 7 passed, exit 0 |
| `uv run --isolated --python 3.12 pytest` | 2094 passed, exit 0 |
| `uv run python tools/spec_check.py`; `uv run python tools/doc_check.py decisions` | exit 0 |
| `tools/trace_check.py --report-only` for M0, M1 P1, M1 I1 | `untested: 0` each |
| `uv run pytest tests/tools/test_ci_workflow.py -n 0` | 144 passed |

## Deviations and assumptions

- The spec edit of RDM-225 (2) has not been through a `spec-reviewer` pass; it is a one-clause
  widening inside D-112 (5) and spec 16 stays `approved` (working agreement of 2026-12-05
  covers a clarification inside an approved decision, after a reviewer pass; the coordinator
  decides whether to run one). The roadmap snapshot hash was regenerated to match.
- Clause (7) for a third file requires an explicit top-level `permissions` that is read-only
  (`read-all`, `{}` or values `read` or `none`). A third workflow is not otherwise constrained.
- `close-phase` section 6 step 1 and the plan's Task 14 text were changed to the three suites
  and the group wording, for consistency; neither was named in the dispatch.
- A hosted `workflow_dispatch` start was not exercised (no push, no CI).
- U5-F7's mitigation at check-ins (confirm `ci.yml` ran on a check-in push) is not added to
  `start-milestone`; the dispatch covered the close only.

## Open items

None from this batch. F5, F7 (check-in side) and F8 stay with the coordinator's decision.
