# M1 P2 Task 01 review fixes (c): the `held` pause reason and one consent per release

Spec edit only, uncommitted. Files: `docs/specs/02-storage.md`, `docs/specs/03-ingestion.md`,
`docs/specs/04-retrieval-tiers.md`, `docs/specs/13-operations.md`. Each header now reads
"Last changed 2026-12-10 (CH-053)". No status changed.

## Changes by requirement

| ID or section | Change |
|---|---|
| Spec 02, section 12, `jobs.pause_reason` | `deferred` is now for ING-290 and a user pause only. The new value `held` is for a held re-embed job only (STO-160, TIR-063). |
| STO-160 | New **The hold** paragraph. The lease holder writes `held` through `enqueue_in`, and nothing else writes it. `enqueue` with `held`, or `enqueue_in` with `held` for anything but an `embed` job with `reembed_chunk_ids`, raises a programming error (`ValueError`) and writes no row. A job leaves the hold only through `append_in` (which keeps it held), `release_in`, a user's `resume` or a cancel. `append_in` and `release_in` now match `pause_reason = 'held'`. `release_in` skips a user-paused (`deferred`) job. New test clauses: `append_in` refuses a `deferred` job; a held job is `paused` with `held`, and a `held` enqueue outside the hold raises; `release_in` stores `consent_ref`; a job the user resumed is left as the resume left it; a re-embed job the user paused after an earlier release stays `paused` with `deferred`. |
| STO-164 | A pause request records `deferred` for a user pause, never `held`. |
| Spec 02, section 21 (uses row) | The row now reads "the `deferred` and `held` starts". |
| ING-251 | The hold writes `pause_reason = 'held'`. Above the ask threshold, one consent is requested per space, naming the set of job ids and their total, and its decision covers exactly that set. A user-paused (`deferred`) re-embed job is neither counted nor queued. |
| Spec 03, section 23 (row 02) | The row now reads "a held (`held`) start and its release (`enqueue_in`, `append_in`, `release_in`)". |
| Spec 04, 5.3 Re-embed job, "Written held" | The row now uses `pause_reason = 'held'` and states that only this hold writes it. |
| Spec 04, 5.3, "Release" step 4 | One consent per space, naming the operation `embed`, the space, the set of job ids (the held re-embed jobs and the end-of-run `embed` job) and the total estimate. Every job of the set stores the decision's `consent_ref`. An approval resumes exactly that set, and a refusal cancels the set (OPS-032, D-058). |
| Spec 04, 5.3, "A user's resume" | A user's pause after the release records `deferred`, so no later release queues or counts the job. Only the user's `resume` does. |
| TIR-061 | Above `budgets.consent.cpu_heavy_ask_minutes`, the set shares one consent. |
| TIR-063 (tests) | The held job is `paused` with `held`. The consent request names exactly the set, every job of the set stores its `consent_ref`, an approval queues the set and a refusal cancels it. A held job the user resumed is not counted. A re-embed job the user paused after an earlier release stays `deferred` through the next release. |
| TIR-125 | No text change. It cites the held job through TIR-063 and 5.3 and does not name the reason. |
| Spec 04, open point 16 | Rewritten to hold only (b), the cancelled re-embed job that leaves stale vectors serving. The options and the owner (M1 P3 planning) are kept, and so is the number. (a) and (c) are settled in the body. |
| Spec 13, section 3 | The `held` pause reason is added to the list of values, and `deferred` names a user pause. |
| OPS-017 | `resume` of a `held` job makes it `queued`, and the release then skips it. |
| OPS-032 | Now reads: "An approval covers only the job, or the named set of jobs of one release (spec 04, 5.3), and the estimate shown." Every job of the set stores the `consent_ref`, an approval resumes exactly that set and a refusal cancels it (D-058). |

### Two gaps closed at the coordinator's request

| ID or section | Change |
|---|---|
| STO-160 | `release_in` now takes `approval_id`: `release_in(txn, job_ids, cost_class, estimates, pause_reason, consent_ref, approval_id)`. With `pause_reason = 'consent'`, it sets `wait_for = 'cost'` and the pending request's `approval_id` on each job of the set (OPS-089). `approval_id` is null when `pause_reason` is null. New test clause: every job of a set is kept `paused` with `consent`, `wait_for = 'cost'` and the same `consent_ref` and `approval_id`. |
| OPS-089 | New rule for a request that covers the set of one release. Every job of the set waits with the same `approval_id`. Cancelling one job while the request is `pending` cancels that job only, and the request stays `pending`. An approval resumes the jobs still `paused` on that `approval_id`, and a cancelled job stays `cancelled`. The request ends `failed` with `job_gone` only when no job of the set is still waiting, or with `job_cancelled` when the last waiting job is cancelled. A denial cancels the jobs still waiting (D-058). |
| OPS-032 | An approval resumes the jobs of the set still waiting on it, and a refusal cancels them. |
| Spec 04, 5.3, "Release" step 4 | While the consent is pending, each job waits with `wait_for = 'cost'` and the `approval_id`. An approval resumes the jobs still `paused` for that consent, a job the user cancelled stays `cancelled`, and a refusal cancels the rest. |
| TIR-063 (tests) | On a host without elicitation, each job of the set waits with `wait_for = 'cost'` and the `approval_id`. When the user cancels one job of the set, the request stays pending, and its approval queues the others while the cancelled job stays `cancelled`. |

The P2 plan's `release_in` signature (`docs/plans/2026-12-10-m1-p2-ingestion.md`) does not yet have `approval_id`. The plan is not mine to edit, so the coordinator needs to update it.

No other file cites spec 04 open point 16. The "open point 16" citations elsewhere are to other files' points.

## Proposed CH-053 row

| Files | Change | Why |
|---|---|---|
| `docs/specs/02-storage.md`, `docs/specs/03-ingestion.md`, `docs/specs/04-retrieval-tiers.md`, `docs/specs/13-operations.md` | (c) How does a release tell a held re-embed job from one a user paused, when both recorded `deferred`? A held job now has its own pause reason, `held`. Only the re-embed hold writes it (`enqueue_in`), and no caller of `enqueue` may choose it. Only `append_in`, `release_in`, a user's `resume` and a cancel change it. A user pause keeps `deferred`, and a release never queues it (STO-160, STO-164, ING-251, spec 04 5.3, TIR-063, spec 13 section 3, OPS-017). (a) Can one consent cover several jobs? Yes. A release above `budgets.consent.cpu_heavy_ask_minutes` asks one consent per space, naming `embed`, the space, the set of job ids and their total estimate. Every job of the set stores the `consent_ref`. While the consent is pending, each job waits with `wait_for = cost` and the request's `approval_id`, set by `release_in` (STO-160). An approval resumes the jobs of the set still waiting, a job the user cancelled meanwhile stays `cancelled`, and a refusal cancels the rest (OPS-032, OPS-089, spec 04 5.3, TIR-061, TIR-063, ING-251). Spec 04 open point 16 now holds only (b). | spec 04 open point 16 (a) and (c), coordinator; D-058 |

## Checks

Re-run after the two gaps were closed, with the same results.

| Check | Exit | Result |
|---|---|---|
| `uv run python tools/spec_check.py` | 0 | 1893 defined, 0 undefined, 0 range problems |
| `uv run python tools/doc_check.py decisions` | 0 | clean |
| `uv run python tools/doc_check.py open-items` | 0 | listing only; spec 04 open point 16 now shows (b) |
| `uv run pytest -q --suite docs --suite config --suite pipeline` | 1 | 947 passed, 1 failed: `test_m0_order_of_work__RDM_210`, the expected failure (the P2 plan is not approved yet) |
