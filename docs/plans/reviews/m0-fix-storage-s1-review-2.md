# M0 storage fix unit S1, round 2: adversarial re-review

| | |
|---|---|
| Unit | Commit `92bdb8a` against `92bdb8a^`: fixes for S1-F1 to S1-F4 of `m0-fix-storage-s1-review.md` |
| Standard | Spec 02 STO-053, STO-162, STO-164, STO-166, STO-167, STO-191, STO-195, STO-197, STO-198, STO-288, STO-289; master MST-020 |
| Inputs | `docs/plans/reports/m0-review-fix-storage-s1-r2.md` (deviations 1 to 5) |
| Method | Read the diff of `storage/{jobs,lease,protocols,worker}.py` and the changed tests in full, with the surrounding lease, corpus-write and worker code. Probe tests in `tests/_review_s1r2/`, run alone, then deleted. Ran the new tests (`-k "STO_288 or STO_198 or MST_020"`, the lease renewal test, `test_jobs.py`, `test_protocols.py`): all pass on macOS, Python 3.13. Nothing was run on Windows or Linux. |
| Date | 2026-11-29 |

Counts: 0 blocker, 1 major, 3 minor. All four are confirmed by a probe.

## S1R2-F1 Corruption found inside a handler fails the job, writes to the corrupt corpus, and does not halt it

| Field | Content |
|---|---|
| ID | S1R2-F1 |
| Severity | major |
| Status | confirmed |
| Requirement | STO-288 ("`SQLITE_CORRUPT` ... raises `STO_DB_CORRUPT` for that corpus, writes nothing to it, and points to `doctor` ... Neither is retried automatically"); STO-164 (`failed` is final); S1-F3's fix ("STO_DB_CORRUPT halts work on the corpus") |
| Where | `src/retrellysrag/storage/worker.py:607-611` (`_run`: any `RagError` other than `STO_DISK_FULL` from the handler becomes `JobOutcome("failed", ..., exc.code)`); `worker.py:552-554` (the halt is only reached when the job-change write itself raises `STO_DB_CORRUPT`) |
| Scenario | The usual place corruption shows up is a unit write or read inside the handler: `ctx.checkpoint`, `ctx.done` or `ctx.stop_reason` (a `control_requested` read). The `RagError` reaches `_run`, which makes it a `failed` outcome with `error_code = 'STO_DB_CORRUPT'`. `finish(failed)` is then written to the corrupt database (it usually succeeds when the damaged page is elsewhere), the job is final and cannot resume after `doctor` or restore, no "run doctor" line is logged, the corpus is not halted, and the next tick claims and runs the next job on the same corrupt database. The halt added by the fix only covers a corrupt `finish`/`requeue` and errors that escape `_step` itself. |
| Evidence | Probe: `SqliteJobQueue.checkpoint` patched to raise `storage_error("STO_DB_CORRUPT")` once; two one-unit jobs, in-process `run_worker`. Result: first job `failed` with `error_code = 'STO_DB_CORRUPT'`, second job claimed and `succeeded`, no log line containing "doctor". The new test `test_corrupt_database_at_a_job_change_stops_the_corpus__STO_288` patches only `finish`, so it does not see this path. |
| Suggested fix | In `_run`, treat `STO_DB_CORRUPT` from the handler like the job-change case: no `finish`, call `_halt(state, token, job.job_id)` and leave the job `running`. Add a test whose handler checkpoint raises `STO_DB_CORRUPT`. |

## S1R2-F2 A yield (or stop) while a disk pause is pending turns the pause into a requeue, and the job reruns without `resume`

| Field | Content |
|---|---|
| ID | S1R2-F2 |
| Severity | minor |
| Status | confirmed |
| Requirement | STO-288 ("a job in progress is paused with `pause_reason = 'disk'` and does not retry until `resume`"); STO-191; STO-166 |
| Where | `src/retrellysrag/storage/worker.py:477-483` (new: a yield is honoured while a change is pending); `worker.py:312-336` (`_on_release`: the pending change is tried once, and if it fails the same job is then requeued like any other `running` job) |
| Scenario | A job's finish meets a full disk, the disk pause also fails and is pending with backoff. Another process requests a yield (the fix now honours it here; a worker stop or `close` takes the same path). The release hook tries the pause once more; it fails; the hook then calls `requeue` on the same job. If that small write gets through, the job is `queued` with no pause reason and is claimed again automatically. If it fails too, the job stays `running` and the next holder's step 6 sets it `queued` with `crash_resumes + 1`, and it runs again. Either way the job retries without `resume`, against STO-288, and in the second case each round costs a crash resume until `STO_JOB_CRASH_LOOP`. |
| Evidence | Probe: `finish` patched to always raise `STO_DISK_FULL` (requeue not patched); after the pause was pending, `yield_requested = 1` was set in the registry. Right after the yield the job was `queued`; 6 s later it was `running` again with `attempts = 2`, and the finish calls were `succeeded, paused/disk, paused/disk, succeeded, paused/disk`. The new backoff test stops at the yield and does not check the job's state afterwards. |
| Suggested fix | In `_on_release`, do not requeue a job whose pending change is a disk pause (or a cancel or user pause); leave it as it is. Better still, let the requeue at release itself write `paused` with `disk` for that job, so a smaller write that gets through records the pause. Add the job-state check to the yield test. |

## S1R2-F3 A WAL checkpoint still runs on the corpus right after the corruption halt

| Field | Content |
|---|---|
| ID | S1R2-F3 |
| Severity | minor |
| Status | confirmed |
| Requirement | STO-288 ("writes nothing to it"); report deviation 4 ("The release at halt writes nothing to `corpus.db`: ... no WAL truncate") |
| Where | `src/retrellysrag/storage/worker.py:518-521` (`_claim_and_run` runs `_wal_checkpoint(state.store, "PASSIVE")` after `_run` returns, without checking `state.halted`) |
| Scenario | A job's `finish` raises `STO_DB_CORRUPT`; `_leave` halts the corpus and releases the lease; `_run` returns to `_claim_and_run`, which sets `dirty` and runs `wal_checkpoint(PASSIVE)` on the corrupt database. A checkpoint copies WAL pages into the main file, which is a write to a file that `doctor` is about to examine, and it happens after the process gave the lease up, so it can overlap with the next holder. |
| Evidence | Probe: `_halt` and `_wal_checkpoint` wrapped; `finish` raises `STO_DB_CORRUPT`. Recorded checkpoint calls: `[('PASSIVE', halted=False), ('PASSIVE', halted=True)]`: one PASSIVE checkpoint ran after the halt. |
| Suggested fix | Skip the post-job checkpoint (and `dirty`) when `state.halted`, as `run()` already does for the truncate. |

## S1R2-F4 The MST-020 scan misses process pools and launchers in submodules

| Field | Content |
|---|---|
| ID | S1R2-F4 |
| Severity | minor |
| Status | confirmed |
| Requirement | MST-020; R3-F15 ("the scan flags every process launch"); S1-F4 |
| Where | `tests/storage/test_worker.py:873-896` (`LAUNCHERS`, `_launcher`) |
| Scenario | A later module parallelises parsing with `multiprocessing.Pool(4)`, `from multiprocessing import Pool`, `multiprocessing.get_context('spawn').Pool(2)` or `multiprocessing.Manager()` (which starts a server process), or imports `ProcessPoolExecutor` from `concurrent.futures.process`, or `create_subprocess_exec` from `asyncio.subprocess`. Each starts child processes that can outlive a killed server on POSIX, and the scan passes. `ProcessPoolExecutor` is listed, so pools are meant to be covered. |
| Evidence | Probe on `violations()`: all six forms above returned `[]`. A launcher bound by assignment (`p = subprocess.Popen; p([...])`) is also missed; that one is acceptable given deviation 5. The planted-file test itself is sound: removing alias resolution makes `alias_popen.py`, `from_alias.py`, `os_alias_exec.py` and others fail. |
| Suggested fix | Add `Pool` and `Manager` to the `multiprocessing` rule (any `multiprocessing*` module, as for `Process`), and match `concurrent.futures.*` and `asyncio.*` submodules by their top two parts; add planted files for them. |

## Checked and found sound

| Area | What was checked |
|---|---|
| S1-F1 fence | `record_failure` and `resolve_subject` take the token first, check its corpus, and write through `write(lease=..., content=True)`: verifier (with the STO-198 renewal) outside, fence first inside `BEGIN IMMEDIATE`, rollback and `LeaseLost` on refusal. The protocol matches. The remaining unfenced `store.write` calls in `src/` are enqueue, control, resume (STO-053 exceptions), `requeue_orphaned` (the fence raise itself) and `purge_finished` (a `clean`/housekeeping primitive of spec 13, unchanged here). The contract test fails if `lease=` is dropped (the successor's writes would then raise) and checks all three stale writes. |
| S1-F2 renewal | `_renew` catches `RagError`, `sqlite3.Error` and `OSError` from `_beat`, logs the code at warning, and goes through `_mark_lost`: lost flag, heartbeat stopped, Release update (its own failure is logged), `worker.lock` freed. Called from the release hook it re-enters the `RLock` safely, and `_release_held` returns on `dropped`. The worker maps `LeaseLost` from a checkpoint, a claim or a job-change write to `_lost`, leaving the job `running`; the claim path frees the slot. |
| S1-F2 eagerness | The renewal runs only when the process's own last good heartbeat is older than `lapse_s - heartbeat_s`, so a renewal that fails means the heartbeat thread has also failed for about a lapse (or the clock jumped), and the registry wait has already run its busy timeouts. Giving the lease up then is what STO-198 says ("otherwise raises `LeaseLost`"). Each such loss costs one `crash_resumes` at recovery (STO-166 counts every recovery), which is far better than the old permanent `failed`. No requirement is broken. |
| S1-F3 disk path | The conversion covers `succeeded`, `failed` and requeue; cancel and user pause are kept. The recursion is one level (`_disk_pause_replaces` is false for a pause). Backoff starts at `election_poll_s` and doubles to 600 s `[CAL]`; the worker's own warning is written once. |
| Deviation 2 (rerun after a converted `succeeded`) | Safe. `finish(succeeded)` deletes checkpoints, writes the result and the run report in the same transaction that failed, so all of it rolled back. The checkpoints stay, `ctx.done` skips the committed units on resume (STO-162), and no run report or result was written for the first run. Only the handler's work after its last checkpoint is redone, as after any pause and resume. |
| Corruption halt | `_halt` clears the token before releasing, so `_on_release` writes nothing (the halted check); `run()` skips the truncate; `_step` skips a halted corpus; a corrupt step 6 releases with `hooks=False`. Apart from S1R2-F1 and F3, nothing else writes to the halted corpus. |
| Tests | The four STO-288 and STO-198 worker tests and the lease test fail on the old code (report) and pass now. Timing: the backoff test needs three tries in 3.2 s where the third falls by about 2.5 s (a 0.7 s margin at 0.5 s ticks; the loop does no database read while the change is pending); the other sleeps only check that nothing more happens. The renewal test has a microsecond-wide window between patching the clock and arming the fault, in which the heartbeat thread could renew with the jumped clock; not a practical flake. |
| F4 test quality | `scan_tree` is the same function the `src/` test uses; the planted expectations are exact lists, so a missed or an extra flag fails. |
