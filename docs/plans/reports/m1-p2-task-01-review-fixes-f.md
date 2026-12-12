# M1 P2 planning: fixes for the CH-056 review (CH-057)

Source: `docs/specs/reviews/p2-planning-ch056.md` (MF-1, MF-2, S-1 to S-9), with the
coordinator's decisions on MF-1 (a compare-and-set primitive, M1, built in P3) and MF-2 (a cap
of `count` on the bound, no exception sentence). No new requirement ID. Not edited: `src/`,
`tests/`, the P2 plan, `docs/changes.md`, the decision log, review files.

## Changes by requirement

### Spec 02 (`docs/specs/02-storage.md`)

| ID or section | Change | Finding |
|---|---|---|
| STO-160 | New paragraph "The consent wait of an existing job" (M1). Any process may call both primitives. Each is one compare-and-set on `state = 'paused' AND pause_reason = 'consent' AND approval_id IS :expected` and returns whether it changed the row. `set_consent_wait(job_id, wait_for, approval_id, expected)` stores a new request. `settle_consent(job_id, approval_id, outcome, consent_ref, reason)` has three outcomes: `approved` (sets `queued` and `consent_ref`, clears `wait_for`, `approval_id` and `pause_reason`), `cleared` (clears `approval_id` only) and `denied` (cancels with `reason` as STO-164 does, with a run report). New test clauses: a stale id misses; `cleared`, then a new id; a wrong `expected` misses; `denied`; a miss on every other job state | MF-1 |
| STO-105 | Test: `coverage`'s marked count equals `count_marked` (2, then 1) | S-8 |
| STO-124 | Test (M3): `abort_build` leaves no mark of the space; other spaces' marks unchanged | S-8 |
| Section 18 | `JobQueue` adds `set_consent_wait` and `settle_consent`. `CorpusStore`'s chunks repository gets `max_chunk_seq()`: `MAX(chunk_seq)` of `chunks`, or 0 when it is empty (M1) | MF-1, S-7 |
| Section 21, section 22 | STO-160's M1 part names the two primitives. The needs table adds `max_chunk_seq` and a new row for the consent wait of an existing job (spec 13) | MF-1, S-7 |

### Spec 04 (`docs/specs/04-retrieval-tiers.md`)

| ID or section | Change | Finding |
|---|---|---|
| 5.3 step 1 | **Allowance:** a batch takes at most `bound.count` less the ids already taken. Ids taken and refused are counted from each batch's checkpoint detail; an id that step 5 left out counts again when taken again. The job skips ids in its `skip`. The write step now runs when the allowance is used up or the selection is empty, and passes the refused ids as `skip`. The idempotence claim is limited to "while the first is `queued` or `paused`" | MF-2, S-1, S-3 |
| 5.3, Bounded jobs | `bound` = {`chunk_seq`, `artifact_seq`, `mark_seq`, `count`}, read in one read transaction. `chunk_seq` comes from `max_chunk_seq()`. `count` covers the ids within the bound that are not in `skip`. The job takes at most `count` ids. The exception sentence is gone: work that comes to want a vector inside the bound later (re-indexed chunks, vectors orphaned while dense was off) waits for the next job, which is classed and asked about on its own | MF-2, S-7 |
| 5.3, the write step | New trigger wording: an `embed` job's used-up allowance or empty selection. `skip` is passed only by an `embed` job, so a vector that is always refused starts no chain of jobs; other callers retry it | S-1 |
| Write step, step 1 | Bound and count read in one read transaction; the count excludes `skip` | S-7 |
| Write step, step 4 | Writes `skip`. "No second job while the first is `queued` or `paused`": with `max_running_jobs` above 1 a second bounded job is possible and safe | S-3 |
| Write step, step 5 | A repeat after a crash asks again, beside the orphaned request | S-3 |
| Write step, new step 6 | After step 4 commits, the caller re-reads the request. If it was denied, `settle_consent` with `denied` cancels the job (D-058). If it ended otherwise, `settle_consent` with `cleared` makes the job wait as after an expiry, and `resume` asks again | S-2 |
| TIR-061 | The job takes at most `bound.count` ids; the estimate excludes `skip` | MF-2 |
| TIR-063 tests | Four new clauses. (1) Cap: a `free` job for N chunks, with N + M chunks coming to want a vector inside its bound (`data.vectors.reuse_grace_hours = 0`), calls the model for at most N and writes a next job for the rest. (2) Always-refused chunk: the model is called once, no next job is written when nothing else remains, and with a later chunk exactly one next job is written, with `skip`; the next ingestion run's step counts the chunk again. (3) A handler's request never elicits on a host that supports elicitation. (4) A request approved or denied between steps 3 and 4 | MF-2, S-1, S-2, S-8 |
| Section 15 needs row | `max_chunk_seq`; `settle_consent` | MF-1, S-7 |

### Spec 13 (`docs/specs/13-operations.md`)

| ID or section | Change | Finding |
|---|---|---|
| Section 4, step 7 | Split in two. **A new job:** the caller fixes the `job_id` and writes the job through STO-160. **An existing job** (`resume`, OPS-033's overrun pause, the request after a `cloud_permission` approval): `set_consent_wait`; a miss ends the new request `failed` with `job_gone` | MF-1 |
| OPS-017 | `resume` stores the new request with `set_consent_wait`, and settles an elicited approval with `settle_consent` | MF-1 |
| OPS-030 | The enqueue path accepts a `paid` or `delegated` job without `consent_ref` only when `needs_consent` is set; the claim always refuses one. The contract test is extended | S-5 |
| OPS-033 | The overrun request is stored with `set_consent_wait` | MF-1 |
| OPS-084 | Writing a `consent` request `expired` also runs `settle_consent` with `cleared` | MF-1 |
| OPS-088 | A `consent` request stores `corpus`, `job_id`, the operation and the estimate in `parameters_json`, so OPS-080's identity includes `job_id` | S-4 |
| OPS-089 and its table | Approve, deny and expire go through `settle_consent`. The compare-and-set needs the same `approval_id`, so a stale request never releases or cancels a job. A miss gives `job_gone` and releases any reservation. Tests: approving a request with no job row; approving a stale request; expiry, then `resume` stores a new id | MF-1, S-8 |
| OPS-134, OPS-164 | Tests: import and restore write no `embed` job, and `status` shows the counts | S-8 |

### Spec 03 (`docs/specs/03-ingestion.md`)

| ID | Change | Finding |
|---|---|---|
| ING-012 | When `st_ino` is 0, the resolved paths decide. Test: letter case on a case-folding file system, a symbolic link, and `st_ino` 0 | S-8 |
| ING-031 | The sync may also write the long job's consent request and audit event | S-6 |
| ING-251 (2) | The estimate counts chunks and artifacts within the bound, and the job takes no more than that count. "No second job while the first is `queued` or `paused`" | MF-2, S-3, S-6 |
| ING-253 | When a `paused` `embed` job is present and work lies beyond its bound or count, `status` names the job. Tests: the `sync` hint shown with no job and not with a `queued` one; the paused-job note | S-8, S-9 |

### Spec 16 and the phase map

| File | Change | Finding |
|---|---|---|
| Spec 16, row `STO 160-168` | The M1 part names `set_consent_wait` and `settle_consent` | MF-1 |
| Phase map, section 2, P3 "Hands on" | The consent wait of an existing job | MF-1 |
| Phase map, section 5, STO-160 | Split: the enqueue parts in P2, the two primitives in P3 with the approvals; the phase cell reads "P2, P3", as SEC-301's does | MF-1 |
| Phase map, 5.1, ING-251 | Adds write step 6 (settled through `settle_consent`) to the P3 clause | S-2 |
| Phase map, 5.1, ING-253 `status` row | Adds the paused-job note (P5) | S-9 |

## Points for the coordinator

- **Cap by selections.** MF-2's cap counts ids taken (selections), not embeddings. Copies by
  hash and refusals count, and an id taken again after step 5's hash guard counts again. So
  model calls never exceed `count`, and the rest goes to the next job.
- **`skip`.** This is an addition beyond the review's fix. Without it, a chunk whose vector is
  always refused makes each job write a successor that retries it, without end (S-1's case,
  which the cap makes worse). Only the write step run by an `embed` job passes `skip`; an
  ingestion run's step, a `prefix` job's step or turning dense on retries those chunks.
- **`max_chunk_seq()`** is new in spec 02 section 18 and has no requirement ID. P2 can build
  it with the write step. It has no phase-map row, because no ID carries it.
- **Step 6 needs `settle_consent`, which is built in P3.** P2 builds the step against its
  `ConsentGate` seam. The ING-251 row in 5.1 puts the real path in P3.
- **Primitives are not fenced.** Like `set_control`, both primitives are any-process
  compare-and-set writes with no lease fence. A `running` job is never matched, so they
  cannot race the holder's checkpoints.

## Checks

| Check | Exit | Result |
|---|---|---|
| `uv run python tools/spec_check.py` | 0 | 1893 defined, 0 undefined, 396 ranges, 0 problems |
| `uv run python tools/doc_check.py decisions` | 0 | |
| `uv run python tools/doc_check.py open-items` | 0 | |
| `uv run python tools/trace_check.py --milestone M1 --report-only` | 0 | report only |
| `uv run pytest -q --suite docs --suite config --suite pipeline` | 1 | 947 passed, 1 failed: `test_m0_order_of_work__RDM_210`, expected while the P2 plan is a draft |

## Proposed CH-057 row

| CH | Date | Files | Change | Why |
|---|---|---|---|---|
| CH-057 | 2026-12-11 | `docs/specs/02-storage.md`, `03-ingestion.md`, `04-retrieval-tiers.md`, `13-operations.md`, `16-roadmap.md`; `docs/plans/2026-11-29-m1-phases.md` | **The consent wait of an existing job.** STO-160 adds `set_consent_wait` and `settle_consent` (`approved`, `cleared`, `denied`). Each is a compare-and-set on a job `paused` for consent and waiting on the given `approval_id`. They are M1, built in P3 with the approvals. Spec 13: step 7 split into a new job (the caller writes it through STO-160) and an existing job (`set_consent_wait`). OPS-017, OPS-033, OPS-084 and OPS-089 use the primitives, and a stale or job-less approval ends `job_gone`. OPS-030 accepts a job written with `needs_consent`. A `consent` request stores its `job_id` (OPS-088). **The `embed` bound records `count`.** The job takes at most that many ids, then runs the write step, so its class, estimate and consent cover what it does; the exception sentence is removed. A `skip` list stops a chain of jobs over an always-refused vector. `max_chunk_seq()`; the bound read in one read transaction. Write step 6 settles a request decided between consent and write. Idempotence claims limited to a `queued` or `paused` first job. ING-253 notes a `paused` job that work waits behind. ING-012 falls back to resolved paths when `st_ino` is 0. Test clauses for STO-105, STO-124, ING-012, ING-253, OPS-089, OPS-134, OPS-164, write step 3 and TIR-063 | Must-fix MF-1 and MF-2 and should-fix S-1 to S-9 of `docs/specs/reviews/p2-planning-ch056.md`. The coordinator decided MF-1 (a compare-and-set primitive, M1, P3) and MF-2 (a cap of `count` on the bound) |
