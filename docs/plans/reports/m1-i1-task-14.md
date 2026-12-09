# M1 I1 Task 14: CI workflows (RDM-225)

Plan: `docs/plans/2026-12-06-m1-i1-test-ci-foundation.md`, Task 14. Requirements: RDM-225
(clauses 1 to 7), RDM-224 (4) for the budget step, R-25 (the `with:` allow-list).

## Files

| File | Change |
|---|---|
| `tests/tools/test_ci_workflow.py` | Parser reads unquoted numbers. One generic checker (`_problems`) serves `workflow_problems` (ci.yml) and the new `docs_workflow_problems` (docs.yml); new `shared_documents_problems`; `WITH_KEYS` allows `enable-cache` and `cache-dependency-glob` on `astral-sh/setup-uv`, and `setup-uv` must carry exactly those two values; new tests listed below. Existing planted-copy tables kept, three needles adjusted to the new text |
| `.github/workflows/ci.yml` | `paths-ignore`, `concurrency`, `timeout-minutes: 30` on both jobs, uv cache, budget step |
| `.github/workflows/docs.yml` | New |

## Tests

| Test | What it checks |
|---|---|
| `test_ci_triggers_and_limits__RDM_225` | Both files, all clauses, no problem; the two document lists agree |
| `test_ci_workflow_check_refuses_a_missing_clause__RDM_225` (69 cases) | Each case plants one missing clause in `ci.yml` or `docs.yml`; the unplanted file must be sound, the copy must fail, and the problem list must name the clause (the case's fragment) and must not be a parse error |
| `test_ci_and_docs_document_lists_must_match__RDM_225` | A list shortened in `ci.yml` or lengthened in `docs.yml` fails the shared check |
| `test_ci_documents_list_matches_the_roadmap_text__RDM_225` | The list in the test matches the document definition in the RDM-225 row |
| `test_ci_parser_reads_lists_expressions_and_numbers__RDM_225` | Parser reads filter lists, the concurrency expression, the quoted `if`, an integer and a boolean |
| `test_with_keys_on_uses_steps_are_allowed_per_action__RDM_104` | Adjusted: `version`, `cache` (nested) on setup-uv, `ref` on checkout and an action outside the table still fail, now added to setup-uv's cache block |

## Clauses: test, planted copy, workflow change

The document list is `docs/**`, `.claude/**`, `"*.md"` (`*` does not cross a directory, so
only top-level Markdown files). It is quoted because an unquoted `*` starts a YAML alias.

| Clause | Workflow change | Planted copies that fail (case ids) |
|---|---|---|
| (1) ci.yml on push and pull request, `paths-ignore` for the documents; matrix 3 by 2; lint, format, licence scan, `-m "not manual"`, `--serial`, probes at `-n 0`, supply-chain and trace job | `paths-ignore` on `push` and `pull_request` (same list); budget step added (see below); the rest already stood | `ci push/pull_request without paths-ignore`; `ci push ignores no .claude`; `ci pull_request ignores no docs`; `ci push ignores no Markdown`; `ci push also ignores tests`; `ci push uses paths`; `ci pull_request removed`; `ci one operating system`; `ci one python`; `ci without lint`, `format`, `licence scan in the matrix`, `the parallel run`, `the serial pass`, `ci probes in parallel`, `ci without the probes`, `ci without the supply-chain job`, `ci without the trace check` |
| (2) docs.yml: `paths` for the same documents, one Linux job with lint, `--suite docs`, spec check, `doc_check.py decisions`, trace check | New file, job `docs` on `ubuntu-latest`, Python 3.13 | `docs push/pull_request without paths`; `docs push lacks .claude`; `docs pull_request lacks Markdown`; `docs push also runs on tests`; `docs push uses paths-ignore`; `docs on Windows`; `docs with a matrix`; `docs without lint`, `without the docs suite`, `without the spec check`, `without doc_check decisions`, `without the trace check`; `test_ci_and_docs_document_lists_must_match` |
| (3) `concurrency` per workflow and ref, `cancel-in-progress: true` | `group: ${{ github.workflow }}-${{ github.ref }}` in both files | `ci without concurrency`, `ci does not cancel`, `ci group without the ref`, `ci group without the workflow`, and the three docs copies |
| (4) `timeout-minutes: 30` on every job | On `test`, `supply-chain` and `docs` | One copy per job with the key removed; `ci test job at 360 minutes`; `ci supply-chain job at 31 minutes`; `docs at 60 minutes` |
| (5) `workflow_dispatch` on ci.yml | Already present; kept | `ci without workflow_dispatch`; `docs gets workflow_dispatch` (docs.yml may not have it) |
| (6) `setup-uv` with `enable-cache: true`, `cache-dependency-glob: uv.lock` | `with:` on all three `setup-uv` steps | Cache removed per job; `ci cache switched off`; `ci cache without enable-cache`; `ci cache keyed on another file`; `ci cache without a key`; two docs copies |
| (7) `permissions: contents: read`, 40-character SHAs, no `pull_request_target` | Unchanged, now checked in both files | `ci without permissions`, `ci write permissions`, `ci pull_request_target`, `ci unpinned supply-chain action`, `ci unpinned by a short hash`, `docs without permissions`, `docs pull_request_target`, `docs unpinned action` |
| RDM-224 (4) budget step on Linux 3.13, both JUnit files, `--total-limit 300` | Step "Test time budget (RDM-224)" after the serial pass: `if: matrix.os == 'ubuntu-latest' && matrix.python == '3.13'`, `uv run python tools/test_budget.py junit.xml junit-serial.xml --total-limit 300` | `ci without the budget step`, `ci budget on every leg`, `ci budget on Linux 3.12`, `ci budget limit 600`, `ci budget without the serial file`, `ci budget without a limit` |

The older planted-copy tables (bypassed gates, `FT-F1` keys) still run. `if` stays forbidden
everywhere except on the budget step with exactly that expression. Allowed step actions are
now exactly `actions/checkout` then `astral-sh/setup-uv` in every job.

## Red run (before the workflow edits)

The test file was written and run against the unchanged `ci.yml` and no `docs.yml`:

`uv run pytest tests/tools/test_ci_workflow.py -n 0 -q` gave `74 failed, 44 passed`. The 44
passes are the older planted-copy cases, which fail a bypassed workflow and so cannot tell the
old workflow from the new. The 74 failures:

- `test_ci_triggers_and_limits__RDM_225`, `test_ci_runs_locked_install_and_supply_chain_gates__RDM_104`:
  `ci.yml: on.push is None, expected paths-ignore ['docs/**', '.claude/**', '*.md']` and eight
  more problems (no concurrency, no timeouts, no cache, no budget step).
- 69 cases of the missing-clause test: `AssertionError: the unplanted workflow must be sound`
  (ci cases), `FileNotFoundError` for `.github/workflows/docs.yml` (docs cases).
- `test_ci_and_docs_document_lists_must_match__RDM_225`,
  `test_ci_parser_reads_lists_expressions_and_numbers__RDM_225`,
  `test_with_keys_on_uses_steps_are_allowed_per_action__RDM_104`: same causes.

After the edits all 118 cases pass. During the work one planted copy (`ci without the probes`)
first edited a comment, which does not change the workflow; it failed to fail, and was
rewritten to remove the probe step.

## Runs

| Command | Result |
|---|---|
| `uv run ruff check` | all checks passed |
| `uv run ruff format --check` | 276 files already formatted |
| `uv run pytest tests/tools -n 0 -q` | 394 passed |
| `uv run pytest` | 2068 passed (1 min 15 s) |
| `uv run pytest --serial` | 7 passed, 2071 deselected |
| `uv run --isolated --python 3.12 pytest` | 2068 passed (1 min 10 s) |
| `uv run python tools/trace_check.py --milestone M1 --phase I1 --phase-map docs/plans/2026-11-29-m1-phases.md --report-only` | `untested: 0` (was 1); P1 `untested: 0`; M0 `untested: 0` |
| The docs job's commands (`uv run pytest --suite docs`, `spec_check.py`, `doc_check.py decisions`, `trace_check.py --milestone M0`) | all exit 0 (549 docs tests) |

`test_supply_chain_strict.py` passes unchanged. The runs were taken with Task 15's uncommitted
document edits possibly in the tree.

## Deviations and assumptions

1. **The budget step did not exist in `ci.yml`.** The dispatch said to keep it, and RDM-224 (4)
   and the task text require it, so I added it. It needs an `if:` on one step; the checker
   forbids `if` everywhere else and compares this one exactly.
2. **Concurrency group is `workflow-ref`, not `workflow-branch name`.** With `github.ref`, a
   push and a pull request on one branch have different refs and do not cancel each other; a
   newer push or a pull-request update cancels its own predecessor. The branch-name form
   (`head_ref || ref_name`) would let a fork's pull request from a branch named `main` cancel
   the real `main` run. Clause (3) says "same branch"; I read it as the same ref.
3. **`docs.yml` runs `ruff check` only, not `format --check`.** RDM-225 (2) says "lint", and (1)
   lists format separately. A change to both documents and code also runs `ci.yml`, which
   formats.
4. **The docs job runs `uv run pytest --suite docs` with the default `addopts`**, so `network`,
   `completion` and `manual` tests stay out (none are in the docs suite) and the run is
   parallel.
5. **The trace check in both workflows stays `--milestone M0`** (as in `ci.yml` today).
   Moving it to M1 is a decision for the milestone close.
6. A documents-only push to a branch with a required `ci.yml` check would leave that check
   skipped; no branch protection exists yet, so nothing depends on it.

## Open items

- Only a hosted run can show that GitHub applies `paths-ignore` and `paths` as written (a
  documents-only push runs `docs.yml` alone; a mixed push runs both), that `cancel-in-progress`
  cancels, that `setup-uv`'s cache restores on the second run, and that the budget step passes
  at 300 s on the runner (the figure is a `[CAL]` start; Task 16's runs calibrate it, as does
  the 30 minute limit).
- The `setup-uv` input names (`enable-cache`, `cache-dependency-glob`) were taken from the task
  text; the pinned version could not be checked offline.

## CH rows proposed

None: no plan, spec or kickoff text changed.
