# M0 storage fix unit S1: adversarial re-review

| | |
|---|---|
| Unit | Commit `732c71f` against `732c71f^`: fixes for R1-F1, F3 to F8, F10 to F12 and R3-F1, F3, F11, F15 (M0 plan Tasks 13 to 19) |
| Standard | Decision log (D-029, D-050, D-058); spec 02 STO-051, STO-053, STO-143, STO-161 to STO-168, STO-190 to STO-199, STO-288, STO-289, acquire steps 3, 5 and 6, Heartbeat, Release; master MST-020 |
| Inputs | `docs/plans/reports/m0-review-fix-storage-s1.md`; `docs/plans/reviews/m0-r1-storage-concurrency.md`; `docs/plans/reviews/m0-r3-test-quality.md` |
| Method | Read `storage/{lease,corpus,jobs,worker,originals,slots,oslock,sqlite,protocols}.py`, the changed tests and `tests/support/lease_holder.py` in full. Ran `uv run pytest tests/storage` (341 passed, 1 deselected, 161 s, macOS, Python 3.13) and `tools/trace_check.py --milestone M0` (untested: 0). Probe tests in `tests/_review_s1/`, run alone, then deleted. Nothing was run on Windows or Linux. |
| Date | 2026-11-29 |

Counts: 0 blocker, 2 major, 2 minor. All four are confirmed by a probe.

## S1-F1 Dead-letter writes of the holder carry no lease and no fence

| Field | Content |
|---|---|
| ID | S1-F1 |
| Severity | major |
| Status | confirmed |
| Requirement | STO-053 ("Every write of the lease holder is fenced inside its transaction (STO-197)"; dead letters are not among the writes any process may make, apart from the work-item sweep); STO-197 (lease-carrying writes include every content write of the holder); STO-167; MST-042, ING-292 |
| Where | `src/retrellysrag/storage/jobs.py:701-744` (`record_failure`, `self._store.write(name="job.dead_letter")` at 718, no `lease`); `jobs.py:746-753` (`resolve_subject`, write at 748, no `lease`); `src/retrellysrag/storage/protocols.py` `JobQueue.record_failure` and `resolve_subject` (no lease parameter) |
| Scenario | Holder A (generation 1) runs an ingest job and stalls in a handler. B takes over (generation 2), raises the fence, recovers the job, ingests document X successfully and calls `resolve_subject("document", X)`. A resumes and, before its next checkpoint, records the parse failure it saw for X with `record_failure`. The row is reopened (`resolved` becomes `open`, `attempts` reset), so the dead-letter list and the run report show a failure for a document that was ingested. In the other order, A's late `resolve_subject` marks a failure B just recorded as `resolved`. In M0 no production handler calls these yet; the API gives an M1 caller no way to fence them. |
| Evidence | Probe: fence at 1, job claimed at generation 1; `requeue_orphaned` at generation 2; a checkpoint with the generation 1 token raised `LeaseLost`, but `record_failure` and `resolve_subject` with no token both committed: `dead_letters` held `('file:a', 'resolved', <job id>)`. `test_each_lease_carrying_write_below_the_fence_changes_nothing__STO_197` does not list them, because they cannot take a token. |
| Suggested fix | Give `record_failure` and `resolve_subject` a `lease` argument and pass it to `write(lease=...)`, update the protocol, and add both to the STO-197 test. Optionally have `write()` refuse a change to a holder-only table when no lease is given. |

## S1-F2 A failed STO-198 renewal raises a storage error, not `LeaseLost`, and the worker then fails the job for good

| Field | Content |
|---|---|
| ID | S1-F2 |
| Severity | major |
| Status | confirmed |
| Requirement | STO-198 ("it runs the heartbeat update itself ... proceeds only if that update matches its row, and otherwise raises `LeaseLost` and writes nothing"); STO-195 (any `LeaseLost` route gives the lease up); STO-164 (`failed` is final); STO-034 |
| Where | `src/retrellysrag/storage/lease.py:533-570` (`_verify` and `_renew`; the docstring at 537 says "A registry error of the renewal is raised"); `lease.py:426-436` (`_beat` lets `STO_DB_BUSY`, `STO_REGISTRY_READONLY` and other registry errors escape); `src/retrellysrag/storage/worker.py:537-542` (any `RagError` other than `STO_DISK_FULL` from a handler becomes `JobOutcome("failed", ...)`) |
| Scenario | A holder's own heartbeat is older than `lapse_s - heartbeat_s`, either because the heartbeat thread has been failing on a busy or read-only registry for that long, or because the laptop slept. The next checkpoint runs the renewal. The renewal's registry write fails with `STO_DB_BUSY` (after the 4 x 30 s busy waits) or `STO_REGISTRY_READONLY`. `checkpoint` raises that `RagError`, the handler propagates it, and `_run` turns it into a `failed` final state with that code. With `LeaseLost`, as STO-198 states, the lease would have been given up and the job left `running` for the next holder to recover and resume after its last unit. A transient registry problem becomes a permanently failed job. If the registry stays read-only, the `finish` also cannot pass its own renewal, so it is retried at every tick until the registry recovers (see S1-F3) and then lands as `failed`. |
| Evidence | Probe 1: after acquire, heartbeat thread stopped, `_wall_now` moved 100 s ahead, `registry.readonly` returning True: `claim_next(token)` raised `RagError` with code `STO_REGISTRY_READONLY`, not `LeaseLost`. Probe 2: an in-process `run_worker` with a two-unit handler; after the first unit the wall clock jumps 30 s and the renewal's `_beat` raises `STO_DB_BUSY` once. The job ended `failed` with `error_code = 'STO_DB_BUSY'`. |
| Suggested fix | In `_verify` (or `_renew`), treat a renewal that raises as "did not match its row": mark the lease lost and return False, so `write()` raises `LeaseLost` (log the registry code at warning). Add a test in which the renewal's registry write fails and the job stays `running` and is recovered. |

## S1-F3 A pending job change that failed with `STO_DB_CORRUPT` or `STO_DISK_FULL` is retried at every tick, logging an error each time

| Field | Content |
|---|---|
| ID | S1-F3 |
| Severity | minor |
| Status | confirmed |
| Requirement | STO-288 ("Neither is retried automatically"; a disk-full job is paused and "does not retry until `resume`"); STO-289 (`STO_DB_CORRUPT` and `STO_DISK_FULL` are logged at error); STO-191 (a yield request is honoured at the next checkpoint) |
| Where | `src/retrellysrag/storage/worker.py:489-511` (`_leave` keeps any `RagError` as `pending`); `worker.py:431-432` (`_step` retries it before anything else at every tick); `src/retrellysrag/storage/sqlite.py:150-163` (`storage_error` logs these codes at error on every raise) |
| Scenario | A job finishes, and `finish` fails with `STO_DB_CORRUPT` (a damaged `corpus.db`) or `STO_DISK_FULL` (the pause write itself hits the full disk). The change is kept pending and written again at every tick (1 s at the defaults) for as long as the process holds the lease. Each attempt logs one error line, about 86,400 a day. The holder never reaches its yield check while the change is pending, so another process's yield request waits forever. Retrying `STO_DB_BUSY` is what R1-F4 asked for; retrying the two non-transient codes is what STO-288 rules out. |
| Evidence | Probe: `SqliteJobQueue.finish` patched to raise `storage_error("STO_DB_CORRUPT")`, in-process `run_worker` with `election_poll_s = 2` (tick 0.5 s). In 4 s, `finish` was called 10 times and 10 error log lines named `STO_DB_CORRUPT`. At stop, the release hook requeued the job (`queued`). |
| Suggested fix | Retry only `STO_DB_BUSY` at each tick. On `STO_DB_CORRUPT`, log once and give the lease up (the corpus needs `doctor`). On `STO_DISK_FULL`, log once and retry at the election poll interval or with a backoff, without flooding the log. |

## S1-F4 The MST-020 launch scan misses aliased and `from`-imported launches

| Field | Content |
|---|---|
| ID | S1-F4 |
| Severity | minor |
| Status | confirmed |
| Requirement | MST-020 (no resident daemon); R3-F15's fix ("the scan flags every process launch") |
| Where | `tests/storage/test_worker.py:682-701` (`LAUNCHERS` and `_launch` match only `<module>.<name>` with the literal module name, or a bare `Popen`, `Process` or `check_output`) |
| Scenario | A later module starts the worker with `import subprocess as sp` then `sp.Popen([sys.executable, "-m", "retrellysrag.storage.worker"])`, or with `from subprocess import run` then `run(["retrellys", "worker"])`. The child outlives the server on POSIX and the test still passes. |
| Evidence | Probe on `violations()`: an aliased `sp.Popen` of the worker, `from subprocess import run` with `run`, `from subprocess import call` with `call`, `from os import posix_spawn` with `posix_spawn`, and `multiprocessing.get_context('spawn').Process` were all reported as `[]`. `src/` has no process launch today, so nothing is missed yet. |
| Suggested fix | Resolve import aliases (`import x as y`, `from x import name [as z]`) from the module's `Import` and `ImportFrom` nodes before matching, and also flag any `ImportFrom` of a launcher name. Add these forms to `test_scan_flags_what_mst_020_forbids__MST_020`. |

## Checked and found sound

| Area | What was checked |
|---|---|
| STO-197 fence in every lease-carrying write | Claim, checkpoint (also for an already-done unit), `finish` in every state, `requeue`, and content writes all run `write(lease=...)`: the verifier first, outside the transaction; then `BEGIN IMMEDIATE`, the version check, and the fence query before any other statement (`corpus.py:299-312`, `sqlite.py` `write_txn`). A refusal rolls back, logs both generations at warning, tells the lease handler after the rollback, and raises `LeaseLost`. Enqueue, control and resume carry no lease, as STO-053 allows. The only check outside a transaction is `fence_check` before purge's file deletes, followed by the fenced row transaction. |
| Purge with no known row (deviation 2) | Safe: the verifier (and so the STO-198 renewal) still runs first, and with no `originals` row nothing is deleted and nothing is written. A row known at the read is fence-checked before any delete. A row whose file is already gone is finished by a re-run (`freed` is 0). |
| Generation and step 6 | `g = 1 + max(row, fence, highest job)`. The corpus values are read before the registry transaction; the row is re-read inside `BEGIN IMMEDIATE`, and every fence value issued by a live registry is at most the row's generation, so a stale corpus read cannot reissue a number. After a lost registry, step 3 is serialised by the OS lock and step 5 does not run on a missing row. Step 6 (`requeue_orphaned`) inserts a missing fence row at the highest job generation, raises it with `CAST(value AS INTEGER) < g` and recovers older jobs in one transaction; a fence at `g` or above is `LeaseLost` and the lease is given up (Release update and lock freed under the re-entrant mutex). `STO_DB_BUSY` is retried after each heartbeat interval while the heartbeat thread runs; any other error releases and re-raises. Traced: two step-5 racers; a holder stalled inside its own step 6 (its raise commits, the successor's later raise fences it, its next write meets the renewal or the fence); a crash after step 3 or step 5 (the next taker sees `holds_os_lock = 1` or a lapsed heartbeat). |
| STO-195 case (b) | A unit transaction begun before the successor's raise holds the write lock, so the successor's step 6 waits, then recovers the job after the committed unit. The cross-process test drives exactly this, and the "meets the fence" test checks that `worker.lock` is freed. |
| STO-198 | Age is measured with `datetime.now(UTC)` against the `heartbeat_at` this process last wrote. A forward jump renews; a backward jump is consistent with other processes' lapse test, which uses the same clock. A re-read row older than the margin is renewed, never taken as confirmation; an unreadable row falls back to the process's own heartbeat, which is within the margin. Apart from S1-F2, the renewal runs on the writing thread, outside any transaction. |
| `LeaseLost` routes (STO-195) | Heartbeat (`_mark_lost` drops when the mutex is free), verifier, fence handler, step 6 and renewal all set the lost flag, stop the heartbeat, run the Release update and free `worker.lock` once (`dropped`, under the mutex). When the mutex is busy, the worker's next `_step` (`lease.lost` then `release`) or the next write does it. The heartbeat thread freeing the lock while the main thread has a fenced transaction open is safe: a passing fence check means no successor raise has committed, so any third process stops at step 3 or step 6. `OsLock` is `thread_local=False`, so a release from the heartbeat thread works (POSIX `flock`, Windows `LockFileEx`). |
| Jobs and worker | Claim SQL matches STO-161 (slot filter, `kind IN (...)`, an empty list claims nothing, `None` claims any kind; the worker always passes its handler kinds). The slot is freed when the claim takes nothing or a job that is not `cpu-heavy`, and in `finally` after the job. `should_preempt` uses the claim's filters with the next claim's slot state (a held slot counts as free). Pending controls take effect on recovery (cancel wins even at the crash limit; pause unless the limit fails it), on `requeue`, and on the runner's pause (a pending cancel wins). `pause_reason` is written with the request, kept when applied, cleared by resume, by a cancel request and at every final state. `STO_DISK_FULL` from a handler or checkpoint pauses with `disk`. A failed `finish` or `requeue` is retried before anything is claimed, is tried once more at release, and is dropped on `LeaseLost`. |
| STO-051 | `read()` on a write store sets `query_only` for its transaction; the probe statement used by the corpus-store and contract tests is a valid INSERT on a writable transaction, so those tests are not vacuous. Only `exempt` of `document`, `propagation` or `swap` lifts the bound; other values raise `ValueError`. |
| Protocols | Every method of `CorpusStore`, `JobQueue`, `WorkerLease`, `OriginalsStore` and `Maintenance` in `protocols.py` has exactly the parameter names, kinds and defaults of its implementation (checked with `inspect.signature`). |
| Tests | The STO-197 test leaves the job `running` at the stale generation, so only the corpus fence can refuse each write. The STO-198 tests fail if either renewal path is removed. The case (b) and "meets the fence" tests are deterministic: the order comes from the write lock and stdin gates, not from sleeps. Sleeps are margins over 0.5 s, 2 s and 3 s thresholds (0.7 s, 2.3 s, 3.5 s); the timing assertions are lower bounds (`>= 1.5` over two 1 s waits). CI runs `pytest -m "not manual"`, so the `slow` tests run on Windows, macOS and Linux for Python 3.12 and 3.13. The R1-F7 and R3-F3 worker tests fail on the old behaviour, and the unknown-kind job test fails at once if the claim ignores kinds. |
| Not findings | Two `WorkerLease` objects in one process share the per-path `OsLock`, so one could take over from the other at step 3. This predates the unit; `src/` creates one per worker run, and the docstring limits it to one per process. The protocol default `kinds=None` (any kind) puts the STO-161 filter on the caller; the only runner passes its kinds. The plan's map still names one test each for STO-195 and STO-288; the new case (b) and disk-pause tests exist and pass. |
