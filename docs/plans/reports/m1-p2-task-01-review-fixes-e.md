# M1 P2 planning: fixes for the re-embed marks review (CH-056)

Source: `docs/specs/reviews/p2-planning-reembed-marks.md` (M-1 to M-5, S-1 to S-11), with the
coordinator's decisions on M-2 to M-5, and three items from
`docs/plans/reports/m1-p2-plan-revision-2.md` (ING-012, the ING-251 split row, the P2 and P3
lines of the phase map). No new requirement ID. Not edited: `src/`, `tests/`, the P2 plan,
`docs/changes.md`, the decision log, review files. Code comments and
`tests/tiers/test_indexing.py:953` are left to P2 Task 27.

## Changes by requirement

### Spec 02 (`docs/specs/02-storage.md`)

| ID or section | Change | Finding |
|---|---|---|
| STO-093 | The re-embed sentence now says the call marks the chunk in each space (`reembed_marks`) in the same transaction, and the old vector serves until replaced; with dense off it marks nothing | M-1 |
| Section 5 table, `reembed_marks` | `mark_seq` INTEGER `AUTOINCREMENT`; unique (`model_fingerprint`, `chunk_seq`) | M-2 |
| Section 5, Re-embed marks | Writer marks every space, any state (`retired` included); no space, no row. Reads add `max_mark_seq()` and a `max_mark_seq` limit on `marked` and `count_marked`. Deletion adds `abort_build`. New Tests row under STO-109 and OPS-101 | M-2, S-4, S-5 |
| STO-105 | `coverage` returns the marked count | S-3 |
| STO-109 | Test clause points to the section 5 tests | S-5 |
| STO-124 | `abort_build` deletes the space's marks; a `retired` space keeps and receives marks | S-4 |
| STO-160 | Signature adds `job_id`, `consent_ref`, `wait_for`, `approval_id`; "Consent fields" paragraph (`wait_for` and `approval_id` only with `needs_consent`, else `ValueError` and no row); test clause | M-4 |
| Sections 18, 21 | `JobQueue` and `VectorIndex` rows; the STO-160 M1 part names the consent fields | M-4 |

### Spec 04 (`docs/specs/04-retrieval-tiers.md`)

| ID or section | Change | Finding |
|---|---|---|
| 5.3 step 1 | Selection is inside the job's `bound`; each chunk once; a refused id is not reselected by the same job (kept in its checkpoint detail); an empty selection runs the write step for work outside the bound, then `succeeded` | M-2, M-3, S-2 |
| 5.3 step 5 | A mark left by the hash guard keeps its `mark_seq`, so it stays inside the bound | M-2 |
| 5.3, Re-embed marks | Marks in every space of the corpus | S-4 |
| 5.3, Bounded jobs (new paragraph) | `bound` = {`chunk_seq`, `artifact_seq`, `mark_seq`} at write time; later work waits for the next job; why two running jobs of a space (`max_running_jobs` above 1) are safe | M-2, M-3 |
| 5.3, The write step (replaces "the end-of-run `embed` job") | Dense on only; triggers: end of an ingestion run, end of a `prefix` job that marked chunks (M4), an `embed` job's empty selection, `index.dense` turned on. A cancelled or failed job, a denial, a restore and an import write none; the next run's step does, and `status` shows the counts. Steps: read (present = `queued` or `paused` without a pending `cancel`; `running` does not count; distinct count; fix the `job_id`), estimate, consent outside any transaction (a job handler takes step 7; elicitation possible only for the dense-on tool call; `approved_told`, `approved`, `pending`, `refused`), write through `enqueue_in` with the bound and consent fields, and "present after all" (the pending request becomes `failed` with `job_gone`). Notices: `TIR_EMBED_QUEUED` or `OPS_APPROVAL_PENDING` | M-2 to M-5, S-2, S-3, S-6, S-7 |
| TIR-007 table | The prefix-job row also covers the write by an `embed` job (`system`, `one_off`); new row for dense turned on (`user_call` or `escalation`, `eager`) | M-3, M-5 |
| TIR-025 | Marks in every space of the corpus; dense on again goes through the write step | S-4, M-5 |
| TIR-026 | The write step writes every named `embed` at the end of the run | M-4 |
| TIR-028 | Dense on runs the write step for each `active` or `building` space; dense off writes no `embed` job; the `embed` row's class cell counts within the bound, each chunk once | M-5, S-2 |
| TIR-061 | Distinct count within the bound; the job embeds nothing outside it; `OPS_APPROVAL_PENDING` for a paused job | M-2, S-2, S-6 |
| TIR-063 | Durability in every space (`retired` kept for rollback); consumption within the bound. New tests: a wanting and marked chunk counted and embedded once; a job written while the only `embed` job is `running` or cancel-pending; the re-check withdrawal (`job_gone`); later chunks and marks not embedded by the bounded job, which writes the next one; two jobs under `max_running_jobs = 2`; dense off writes no `embed` job | M-2, M-3, M-5, S-2 |
| TIR-125 | The `prefix` job's end runs the write step | M-3 |
| 7.1, "Afterwards" | "marks the chunk for re-embedding in each space" | S-1 |
| Section 15 rows (M1 scope, interfaces) | The bounded job and write step; `max_mark_seq` and the consent fields | M-2, M-4 |
| Header | Last changed CH-056; D-058 restored to "observes" (also cited in TIR-063's denial test) | S-9 |

### Spec 13 (`docs/specs/13-operations.md`)

| ID or section | Change | Finding |
|---|---|---|
| Section 4, step 7 | `request_consent` records the approval naming the caller's `job_id` and writes no job; the caller writes it `paused` with `needs_consent`, `wait_for` and `approval_id` (STO-160) | M-4 |
| OPS-020 table | Same two rows as TIR-007's table | M-3, M-5 |
| OPS-089 | A request whose job was never written also ends `failed` with `job_gone` | M-4 |
| OPS-101 | `include_vectors = false` drops `reembed_marks`; test clause | S-5 |
| OPS-134 (import), OPS-164 (restore) | Neither writes an `embed` job; the first or next ingestion run's write step does; `status` shows the counts | S-3 |

### Spec 03 (`docs/specs/03-ingestion.md`)

| ID | Change | Finding |
|---|---|---|
| ING-012 | Overlap found by file identity (`st_dev`, `st_ino` after resolution), as ING-017 says | Plan revision 2, open point 2 (coordinator) |
| ING-031 | An unchanged sync may write the ING-251 (2) `embed` job for leftover work, which runs as its own job | S-3 |
| ING-251 (2) | Dense on only; spaces whose `state` is `active` or `building`; bounded job; presence = `queued` or `paused` without a pending `cancel`; distinct count; consent before the write; the run report's notice; leftover marks wait for the next run's step | M-2, M-3, M-5, S-2, S-11 |
| ING-253 | Marked chunks shown from `coverage`; `status` hint that a `sync` writes the job | S-3 |

### Spec 15, spec 16, phase map

| File | Change | Finding |
|---|---|---|
| Spec 15, SEC-093 | `ftp` and `ftps` added to the per-protocol `never` list | S-10 |
| Spec 16, section 11 | STO-160's M1 part adds the consent fields; TIR-063's M3 part is a `building` or `retired` space | M-4, S-4 |
| Phase map section 2, P2 row | P2 builds against protocols for `pick_embedder`, `estimate` and `request_consent`; no P3 dependency | Plan revision 2 |
| Phase map P2 entry; P3 "From P2" | Name the end-of-run estimate and consent request; P3 binds `estimate` (`embed_run`) and `request_consent` | Plan revision 2 |
| Phase map section 5 | STO-160 row adds the consent fields | M-4 |
| Phase map 5.1 | TIR-025 row joined by STO-093 (every space); STO-102/103/107/109 row adds the mark reads and `unmark`; new rows STO-105 (marked count, P2) and ING-251 (estimate and consent through the bound functions, P3; P2 tests through the `IngestEstimator` and `ConsentGate` fakes); ING-253 rows add marked chunks and the `sync` hint | S-3, S-5, S-8, plan revision 2 |
| Phase map 5.2 | TIR-063: `building` or `retired` space (M3) | S-4 |

The phase map leaves the `embed` handler that consumes marks within a bound in P4 (TIR-061,
TIR-063). P2 writes the bound into the job's parameters and runs the write step at the run's
end (ING-251).

## Points for the coordinator

- **S-8 placement.** The review proposed P4 for ING-251's consent clause. Following the
  coordinator's message, the row says P3, where the bound `estimate` and `request_consent`
  arrive. TIR-007 and TIR-061 remain P4 IDs.
- **Who writes an `embed` job after a cancel, failure, denial, restore or import.** No
  event writes one at once. The next ingestion run's write step does (an unchanged `sync`
  is enough, ING-031). `status` shows the wanting and marked counts and the `sync` hint
  (ING-253).
- **Refused vectors in a bounded job.** A vector refused as unstorable makes its chunk want
  a vector again, inside the bound. Step 1 keeps such ids out of the same job by recording
  them in the checkpoint detail (STO-162), so the job ends. P4's plan should test this.
- **Spec 13 step 7 is general.** `request_consent` now writes no job for any caller; every
  job caller writes its own paused job with the consent fields. TIR-007 and STO-160 were
  already neutral about who writes it. The M4 `paid` and `delegated` callers follow the same
  rule.
- **The P2 plan** (not edited) says a raising or unbound seam writes no `embed` job (its
  error-boundary table). That still matches the specs.

## Checks

| Check | Exit | Result |
|---|---|---|
| `uv run python tools/spec_check.py` | 0 | 1893 defined, 0 undefined, 0 range problems |
| `uv run python tools/doc_check.py decisions` | 0 | |
| `uv run python tools/doc_check.py open-items` | 0 | |
| `uv run python tools/trace_check.py --milestone M1 --report-only` | 0 | report only |
| `uv run pytest -q --suite docs --suite config --suite pipeline` | 1 | 947 passed, 1 failed: `test_m0_order_of_work__RDM_210`, the same failure as before CH-054 |

## Proposed CH-056 row

| CH | Date | Files | Change | Why |
|---|---|---|---|---|
| CH-056 | 2026-12-11 | `docs/specs/02-storage.md`, `03-ingestion.md`, `04-retrieval-tiers.md`, `13-operations.md`, `15-security-and-privacy.md`, `16-roadmap.md`; `docs/plans/2026-11-29-m1-phases.md` | **Bounded `embed` jobs and one write step.** Each `embed` job records a `bound` (highest `chunk_seq`, `artifact_seq_high`, `max_mark_seq`) and embeds only the wanting and marked chunks within it, each once, so its class, estimate and consent cover what it does. The write step of spec 04 section 5.3 writes every `embed` job. It runs only with `index.dense` on, at the end of an ingestion run, at the end of a `prefix` job (M4), at an `embed` job's empty selection, and when dense is turned on. A job is present when one is `queued` or `paused` without a pending `cancel`; a `running` job does not count. Order: read, estimate, `request_consent` outside any transaction, write with `enqueue_in`. A request whose job is not written ends `failed` with `job_gone`. `request_consent` writes no job: the caller writes it with the new STO-160 fields `job_id`, `consent_ref`, `wait_for` and `approval_id` (spec 13 step 7, OPS-089). STO-093 marks instead of a list. Marks in every space, `retired` included; `abort_build` deletes them; `mark_seq` AUTOINCREMENT and `max_mark_seq`. Marked count in `coverage`, `corpus_info` and `status`, with a `sync` hint. Restore and import write no job. Mark tests (reads, `unmark`, `copy_vector`, export without vectors). Prefix row of 7.1; `OPS_APPROVAL_PENDING` for a paused job; the worker takes step 7; D-058 back in spec 04's header. SEC-093 adds `ftp` and `ftps`. ING-012 finds overlapping roots by file identity. Phase map: P2 builds against protocols for `pick_embedder`, `estimate` and `request_consent`, P3 binds them, and new 5.1 rows (ING-251 consent in P3, STO-105 marked count) | Must-fix M-1 to M-5 and should-fix S-1 to S-11 of `docs/specs/reviews/p2-planning-reembed-marks.md`. The coordinator decided M-2 (bounded jobs), M-3 (presence check), M-4 (step order and the caller writes the job), M-5 (dense off) and ING-012 (file identity, open point 2 of `docs/plans/reports/m1-p2-plan-revision-2.md`) |
