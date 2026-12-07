# Review of the spec 02 revision (commit e3e8421)

Reviewer: `spec-reviewer` (Opus, high), 2026-11-21. Saved by the coordinator; the
reviewer has no write tool. Verdict: **not ready, 6 must-fix**. The corpus fence
closes R1-F1, R1-F3 and R1-F12 for database writes, but not completely.

## Must fix

| # | Where | Problem | Proposed wording or fix |
|---|---|---|---|
| M1 | STO-195, Heartbeat, step 6 | A holder that finds `LeaseLost` through the fence, step 6 or STO-198 stops its heartbeat but never releases `worker.lock`, so the corpus can have no possible holder for that process's life | "A holder that finds `LeaseLost` by any route (fence check, heartbeat, step 6, STO-198 renewal) rolls back, stops its heartbeat, runs the Release registry update (which changes nothing if the row is no longer its own), releases `worker.lock`, logs at warning and starts no new unit." Test: a resumed stale holder first meets the fence and frees the lock |
| M2 | STO-196, STO-197 vs restore and import (OPS-157, OPS-161, OPS-168) | A restored or imported `corpus.db` carries an older `lease_generation`, so the fence can go down | "Restore and import set the new database's `lease_generation` to the restoring process's own generation before the switch." Matching clause in spec 13 OPS-163 and its needs table |
| M3 | STO-197 list of lease-carrying writes | Misses runner pauses with a reason (`disk`, `budget`, `consent`, `access`) and the retry of a failed `finish` | "...; every change to a job's `state`, `progress_json`, `pause_reason` or `control` that the runner writes (including pauses for `disk`, `budget`, `consent` and `access`); and every content write ..." |
| M4 | STO-195 test case (b) | Cannot run as written: the suspended holder holds the write lock, so the successor cannot commit its raise until it resumes | "(b) inside a unit's write transaction: the second process takes the registry lease (step 5); the test resumes the first, whose unit commits before the successor's raise and whose next write raises `LeaseLost`; the successor's step 6 then commits and it finishes the job. Check the first commits nothing after the raise and every unit committed exactly once." |
| M5 | First STO-196 test | Cannot run as written (open point 12: A keeps `worker.lock`) | "... lets B take over (generation 2) and exit cleanly, kills A (or resumes it until it frees the lock, M1), lets C acquire, checks C's generation is 3, and that a checkpoint with a generation 1 or 2 token changes no row." |
| M6 | STO-198 | The clock is unstated; a monotonic clock misses laptop sleep, the R1-F1 case | "The age is the current UTC wall-clock time minus the `heartbeat_at` value this process last wrote successfully, the same clock other processes use for the lapse test (step 4)." Test a wall-clock jump |

## Should fix

| # | Where | Problem | Fix |
|---|---|---|---|
| S1 | STO-197, section 5 | A missing `lease_generation` row makes every step 6 fail | Insert it with value 0 in the base migration; if missing at step 6, insert it at the highest `jobs.lease_generation` before the raise |
| S2 | STO-198, STO-143 | File writes stay check-then-act; "covers the file writes" claims too much | "narrows, but does not close"; widen open point 14 to vector-file writes; add STO-113 and STO-116 file work; say the renewal and purge's pre-delete check run outside any write transaction |
| S3 | STO-161, STO-165 | SQL lacks the `cpu-heavy` skip (STO-163) and the handled-kinds filter (R1-F8); STO-165 not narrowed for R1-F7 | `AND (:skip_cpu_heavy = 0 OR cost_class <> 'cpu-heavy') AND kind IN (:handled_kinds)`; STO-165: "a higher-priority queued job that the next claim could take" |
| S4 | Acquire steps 3 and 5 | A failure to read the corpus values is not covered | "If the corpus values cannot be read, release the lock, write nothing to the registry and return the error." |
| S5 | STO-253 step 3 | SQLite's backup errors do not name the side | Copy errors are `STO_MIGRATION_NO_SPACE` (disk full) or `STO_MIGRATION_FAILED` naming the backup file; `STO_DB_CORRUPT` only if a `quick_check` of the source then fails; a leftover `.tmp` that cannot be removed is `STO_MIGRATION_FAILED` |
| S6 | STO-143 | Removing directories inside the transaction (STO-051) | Remove empty fan-out directories after the commit |
| S7 | STO-056, error table | The lower-version case gets the "update the plugin" hint | A new code, or a hint covering both cases |
| S8 | STO-164, STO-166 | `pause_reason` of a pause applied by recovery unspecified; a final state keeps `control = 'pause'` | Reason recorded with the request (`deferred` for a user pause); a final state resets `control` to `none` |
| S9 | Spec 13 | Cites "STO-190 to STO-195"; OPS-015 lacks D-058's paused-job cancel; OPS-163 needs M2 | Update spec 13 |
| S10 | `[LIT]` sources | The `checkpoint_fullfsync` and STO-233 Mac figures cite the kickoff state table | Record the runs under `docs/research/benchmarks/` and cite that |
| S11 | Open points 12, 14, 10 (c) | Deferrals with no requirement or milestone | Reserve M1 `STO` requirements with exit tests; a cheap fix for 12: `released_at` lets step 4 proceed as step 5 when the lock is still held long after release |
| S12 | STO-013 | `Box` as a prefix refuses folders such as `Boxes` | Exact match for `Box` and `Box Sync`; prefix for `OneDrive`, `Dropbox`, `Google Drive` |
| S13 | STO-111 | "Read until two reads agree" cannot exclude a torn read | Name a sequence counter written before and after the four counters |
| S14 | Configuration | `lapse_s <= heartbeat_s` gives a zero or negative STO-198 margin | `lapse_s` at least 3 × `heartbeat_s`, else a configuration error (section 20 and spec 12) |
| S15 | `LeaseLost` | Not defined | An internal exception, never a catalogue code or a tool result; log a fence refusal at warning with both generations (STO-289) |

## Owner-confirmation points

| Point | Reviewer's assessment |
|---|---|
| (a) Steps 3 and 5 take 1 plus the greatest of registry, fence and jobs | Sound; the jobs term matters for older or imported databases |
| (b) Heartbeat starts before the step-6 transaction | Sound; needs M1's clean-up on a step-6 loss |
| (c) Applying a control resets it; a pending cancel beats the crash-loop rule, a pause does not | Sound and consistent with D-058; gaps in S8 |

## Checked and sound

The fence check placed first inside `BEGIN IMMEDIATE` orders the old holder against
the successor's raise; no lock is held across the two databases, so no deadlock;
two holders racing at step 6 cannot both win; R1-F1, R1-F3 (a) and (b) and R1-F12
are closed for database writes; `-- foreign_keys: off` matches SQLite's
table-rebuild procedure; the change-2 wording agrees across STO-164 to STO-166 and
Release; STO-061 and STO-143 agree; STO-151 has `originals`; header, README status
and the section 21 row are updated.
