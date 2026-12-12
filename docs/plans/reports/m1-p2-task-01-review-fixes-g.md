# M1 P2 planning: CH-057 verification and plan final review fixes (CH-058)

Sources:

- V-1 and V-2 from "Verification of CH-057" in `docs/specs/reviews/p2-planning-ch056.md`.
- FR-03 and FR-S16 from `docs/plans/reviews/m1-p2-plan-final-review.md`.
- For FR-03, the coordinator's decision within D-092.

No new requirement ID. Not edited: `src/`, `tests/`, the P2 plan, `docs/changes.md`, the
decision log, review files.

## Changes by requirement

| File | ID or section | Change | Finding |
|---|---|---|---|
| Spec 13 | OPS-089 | `job_gone` now applies only when an **approval's** compare-and-set misses. A denial or expiry that misses keeps its state (`denied`, `expired`; STO-032) and changes no job. New test: denying a request whose `job_id` has no row leaves it `denied` and creates no job | V-1 |
| Spec 02 | STO-160 | The same rule: a miss on an approval ends `job_gone`, and a denial or expiry that misses keeps its state | V-1 |
| Spec 04 | 5.3, Bounded jobs | `skip` entries are pairs: an index id and the `max_mark_seq()` read in the transaction that refused its vector. An id is **held out** only while it has no mark above its entry's `mark_seq`. A change after the refusal marks the id again (TIR-063), so it is taken and counted again | V-2 |
| Spec 04 | 5.3, step 1 | The checkpoint detail records each refused id with its `max_mark_seq()`. Ids refused by this job and not marked since, or held out by `skip`, are not taken. The `skip` passed on omits ids no longer held out | V-2 |
| Spec 04 | 5.3, the write step, step 1; TIR-061 | "not in `skip`" becomes "not held out by `skip`". An id marked again is taken by the next job in the chain | V-2 |
| Spec 04 | TIR-063 | New test: a refused chunk whose index text changes while a chain runs is re-embedded by the next job in the chain | V-2 |
| Spec 03 | ING-290 | New "Consent" clause (D-092). For a `cpu-heavy` run, the start operation: fixes the `job_id`, then calls `request_consent` outside any transaction (`origin = user_call`, or `system` when the plugin starts the run, `mode = one_off`), then writes the job through STO-160. `approved_told` or `approved` give a `queued` job (or `paused` with `deferred` on request) with its `consent_ref`. `pending` gives a job `paused` with `needs_consent`, `wait_for = 'cost'` and the `approval_id`, plus `OPS_APPROVAL_PENDING`. `refused` writes no job and returns `OPS_CONSENT_DECLINED`. A `free` run asks nothing. The clause states why MST-035 holds. Tests use a fake gate | FR-03 |
| Spec 03 | Header | D-092 also covers ING-290's consent | FR-03 |
| Spec 13 | Section 4, step 7 (new job) | Names the start of a `cpu-heavy` `ingest` or `sync` run as a caller | FR-03 |
| Spec 13 | OPS-020 table | New row: `cpu-heavy` `ingest` or `sync` run, `user_call` (`system` when the plugin starts it), `one_off` | FR-03 |
| Phase map | Section 2, P2 row | Needs: "`index_changes` (P1); `mark_reembed` and the mark reads are built in P2 (section 5.1)". `mask_url` becomes `redact_url` | FR-S16 (a), (b) |
| Phase map | P3 "From P2" | Names `job_gone` and ING-290's consent request | FR-S16 (c), FR-03 |
| Phase map | 5.1, ING-290 row | Adds the consent request of a `cpu-heavy` run (P3; P2 tests it through the `ConsentGate` fake) | FR-03 |

## Points for the coordinator

- **V-2: I chose the mark, not the hash.** A `skip` entry stores the `max_mark_seq()` read
  when the vector was refused. A change of index text always marks the chunk (TIR-025), and
  `mark_seq` only grows, so "a mark above the entry's value" means "changed since the
  refusal". This avoids rebuilding index text in the write step's count.
- **TIR-007's origin table is unchanged.** It lists the jobs of TIR-028, and an ingestion job
  is not one of them. OPS-020 lists every caller of `request_consent` and has the new row.
- **MST-035.** The job ID is fixed before the request and returned whenever a job is written.
  The call waits for no work; on a host that elicits, it waits only for the person's answer,
  as every elicited consent does (spec 13, step 6).
- **The P2 plan** (not edited) has choice 18 ("asks no consent") and Task 31's no-call
  assertion, which FR-03 removes. ING-290's new test clause replaces them.

## Checks

| Check | Exit | Result |
|---|---|---|
| `uv run python tools/spec_check.py` | 0 | 1893 defined, 0 undefined, 396 ranges, 0 problems |
| `uv run python tools/doc_check.py decisions` | 0 | |
| `uv run python tools/doc_check.py open-items` | 0 | |
| `uv run python tools/trace_check.py --milestone M1 --report-only` | 0 | report only |
| `uv run pytest -q --suite docs --suite config --suite pipeline` | 1 | 947 passed, 1 failed: `test_m0_order_of_work__RDM_210`, expected while the P2 plan is a draft |

## Proposed CH-058 row

| CH | Date | Files | Change | Why |
|---|---|---|---|---|
| CH-058 | 2026-12-11 | `docs/specs/02-storage.md`, `03-ingestion.md`, `04-retrieval-tiers.md`, `13-operations.md`; `docs/plans/2026-11-29-m1-phases.md` | OPS-089 and STO-160: only an approval whose compare-and-set misses ends `failed` with `job_gone`; a denial or expiry that misses keeps its state and changes no job (test added). Spec 04 5.3: a `skip` entry holds the `max_mark_seq()` read at the refusal, and an id marked again since is no longer held out, so the next job in the chain retries it (test added). ING-290: a `cpu-heavy` `ingest` or `sync` run asks through `request_consent` before its job is written. The order is: fix the `job_id`, ask outside any transaction, write the job with the consent fields through STO-160. `pending` gives a job `paused` for consent; `refused` writes no job; MST-035 holds; tests added. OPS-020 has a row (`user_call` or `system`, `one_off`), and step 7 names the caller. Phase map: P2's needs say `mark_reembed` and the mark reads are built in P2; `redact_url`; P3's "From P2" line names `job_gone` and ING-290's consent; the 5.1 ING-290 row adds the consent request | V-1 and V-2 of "Verification of CH-057" in `docs/specs/reviews/p2-planning-ch056.md`; FR-03 and FR-S16 of `docs/plans/reviews/m1-p2-plan-final-review.md`. Coordinator: FR-03 decided within D-092; V-2 settled by the mark |
