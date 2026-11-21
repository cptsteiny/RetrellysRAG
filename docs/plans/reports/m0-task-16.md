# M0 Task 16: Job queue

Status: tests pass on macOS (uv-managed Python). Not committed.

## Files

Created: `src/retrellysrag/storage/jobs.py`, `tests/storage/test_jobs.py`, this report.
No existing file was changed. No `tests/support/jobs_*` module was needed.

## Requirements covered by passing tests

MST-090, MST-091, MST-092, MST-093 (five parts, defaults, peak memory per platform), STO-160,
STO-161 (order, `not_before`, limit, configured limit, `skip_cpu_heavy`), STO-162 (fence, idempotent
unit, rollback, checkpoints kept or deleted), STO-164, STO-165, STO-166, STO-167, STO-168.
STO-053 only as far as: enqueue and control work with no verifier installed.

## For Task 17 (lease)

- `jobs.LeaseToken` is a frozen dataclass (`corpus_uid`, `holder_id`, `generation`) that satisfies the
  `LeaseToken` Protocol of `corpus.py`. `jobs.LeaseLost` is the class of `corpus.py` (re-exported).
  Use these two; define no other.
- `checkpoint` calls `store.write(content=True, lease=token)`, so the verifier of `set_lease_verifier`
  runs first; a "no" raises `LeaseLost` before any SQL. The SQL fence (`state='running' AND
  lease_generation=?`) is a second, independent check. Tests install a verifier that accepts everything
  so the fence is what they test.
- Other leased writes (`requeue`, `finish`) use only the SQL fence; they are not content writes.
- `requeue_orphaned(lease)` is the step 6 hook; it moves `running` jobs with `lease_generation <
  lease.generation`. It does not check that the token is held.
- Generation: `finish` keeps `lease_holder` and `lease_generation` on `succeeded`, `failed` and
  `cancelled` rows (history), so `1 + max(jobs.lease_generation)` still sees them. `requeue`,
  `paused` and crash recovery to `queued` clear them. Crash-loop `failed` rows keep the old values.
- Queue and store belong to one thread (the sqlite connection). The heartbeat thread must not use them.

## For Task 19 (worker loop)

- Runner order per unit: `checkpoint(...)`, then `control_requested(job_id)`, then
  `should_preempt(lease, job)`. On `pause`/`cancel` call `finish(..., "paused"|"cancelled")`; on
  preemption call `requeue`. A `paused` finish clears the control request.
- `claim_next(lease, skip_cpu_heavy=True)` is the way to apply STO-163 when no slot is free; the slot
  itself is Task 18. `should_preempt` ignores slots.
- `finish(report=...)`: pass `counts`, `timings`, `tokens`, `cost_usd` as known. Defaults are `{}`,
  `{}`, `{"input": 0, "output": 0}`, `0.0`. `peak_memory_bytes` is the process peak (not per job) and is
  filled when absent; `dead_letters` is always read from the table by `job_id`. A report is written for
  every `finish`, including `paused` (replaced on the next one), and for crash-loop failures and
  cancels of queued/paused jobs (empty counts).
- `JobFinal` and `JobNotFound` (plain exceptions in `jobs.py`) are raised by `set_control`, `resume`,
  `get`, `control_requested`. Spec 13 names `JOB_FINAL` and `JOB_NOT_FOUND`; the catalog entries are
  not in the code yet, so the engine must map them.

## Deviations and decisions

1. `set_control('cancel')` also cancels a `paused` job at once. STO-164 says `WHERE state IN
   ('queued','running')`, but D-058 says a denial cancels the waiting (paused) job. `pause` on a paused
   job is a no-op; `cancel` on a running job is never downgraded to `pause` by a later `pause`.
2. `purge_finished(older_than)`: STO-168 gives only the primitive. Implemented: `succeeded` and
   `cancelled` jobs with `finished_at < older_than`; `failed` ones with `finished_at < older_than -
   data.jobs.retention_days`. The caller passes `now - retention_days`, so failed jobs live twice as
   long. Open point for spec 13 (OPS-262) to confirm that reading. Dead letters are not purged.
3. `record_failure`: STO-167 does not say what a failure after `resolved` or `dismissed` does. A
   resolved row opens again with `attempts` 1; a dismissed row stays dismissed but updates. Message cut
   to 300 characters.
4. `resume` on `queued` returns the job unchanged; on a `running` job with a pause request it withdraws
   the request; on a final job it raises `JobFinal`. It clears `pause_reason` and `wait_for`.
5. Claim order adds `job_id` as the last tie-break after `created_at` (the same millisecond).
6. User pause of a queued job sets `pause_reason` to NULL (the CHECK has no value for it).
7. `JobRecord` carries more than MST-090 (priority, control, lease, attempts, timestamps, error code).
8. The `JobQueue` Protocol is not defined here (Task 20). No `dead_letters()` listing method was added
   (the plan's interface has none; spec 02 section 18 lists one).

## Open issues

- Windows and Python 3.12 were not run here. The Windows `peak_wset` branch and the Linux and macOS
  units of `resource` are tested with fakes only.
- The full suite passed (504 passed, 1 xfailed) at the time of the run, including Task 15's files if
  they existed then; I did not touch them.
