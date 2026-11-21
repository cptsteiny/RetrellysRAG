# M0 review R1: storage concurrency and crash safety

| | |
|---|---|
| Scope | M0 plan Tasks 7, 12, 14 to 19: `storage/{lease,jobs,worker,slots,migrate,sqlite,corpus,registry,originals,oslock,durable}.py` and their tests |
| Standard | Decision log (D-029, D-031, D-050, D-058, D-102), spec 02 sections 4, 5, 10 to 13, 16, master spec section 9 |
| Method | Code reading, then probe tests in a scratch directory under `tests/` (run on macOS, Python 3.13; the directory was deleted afterwards) |
| Date | 2026-11-20 |

Counts: 2 blocker, 3 major, 7 minor. All 12 are confirmed by a probe. Nothing below was run on Windows or Linux.

## R1-F1 A superseded holder can still claim a job, and the live holder never recovers it

| Field | Value |
|---|---|
| Severity | blocker |
| Status | confirmed |
| Requirement | MST-032 ("Exactly one process at a time holds the worker lease for a corpus and runs its jobs"), D-029; STO-190 ("Only the lease holder ... runs that corpus's jobs"); STO-195 ("every write of the old holder that carries a `lease_generation` check affects zero rows") |
| Where | `src/retrellysrag/storage/jobs.py:297-323` (`claim_next`); `src/retrellysrag/storage/worker.py:346-366` (`_step`); `jobs.py:449-481` (`requeue_orphaned`, run only at acquire) |

**Scenario.** Worker A holds the lease at generation 1 and stalls for longer than `lapse_s`. Examples are a debugger, a VM pause, heavy swapping, or a laptop sleep. Worker B takes the lease by lapse (step 5, generation 2), finishes its jobs, and keeps the lease while idle, which the worker loop does. A resumes. Before A's heartbeat or verifier notices the loss, A's loop runs `_step`. That step checks only `lease.lost(token)`, which only the heartbeat sets, and then calls `claim_next` with the old token. `claim_next` checks nothing against the current holder: its `UPDATE ... SET lease_generation = ?` accepts any generation. A claims job L at generation 1 and starts the handler, so the unit's side effects run (in later milestones a parse, a model call or a paid call). At its first checkpoint the verifier finds the loss and A stops. L stays `running` at generation 1.

B never runs `requeue_orphaned` again, because that runs only in step 6 of an acquire. With `max_running_jobs = 1`, B's `claim_next` returns None for every other job of the corpus. The queue stays blocked until B releases: 300 s with the default idle exit, never with `--idle-exit never` or a session-long server holder. The next holder then counts L's recovery as a crash (`crash_resumes + 1`).

A laptop sleep may widen the window. If `Event.wait` timeouts do not count suspended time, A's heartbeat can stay asleep for up to `heartbeat_s` (10 s) after wake while the wall-clock lapse test in other processes already fires. This was not verified.

**Evidence.**

- Deterministic probe. A child acquired generation 1 and was suspended. An in-process `run_worker` took over (generation 2) and ran a job, then idled. `claim_next(LeaseToken(uid, A, 1))` returned L. Five seconds (10 ticks) later: `L: running 1`, next job `M: queued`, holder row `(W, 2)`.
- Two real worker loops. Worker A was a `worker_entry` subprocess, suspended while it held the lease and idled. Worker W was an in-process `run_worker` that took over. A job L was enqueued and A was resumed. Result: "wedged in 6 of 8 trials". L stayed `running` at generation 1 for at least 7 s while W held generation 2 and idled.

**Suggested fix.** Fence against the current holder inside `corpus.db`, not only against the job row:

1. Keep a `lease_generation` high-water row in `corpus.db`. Each new holder raises it as the first write of step 6, in the same transaction as `requeue_orphaned`.
2. Make `claim_next`, `checkpoint`, `finish` and `requeue` include `AND :gen = (SELECT value ... high-water)` (this also closes R1-F3 and R1-F12).
3. Alternatively, at minimum, call the lease verifier inside the claim transaction.
4. Have a holder also re-run `requeue_orphaned` periodically, for example at each election poll.
5. Add a test in which a stale token's claim changes no row.

This touches STO-161's SQL, so it needs a spec note. Use the `change-decision` skill if the owner prefers another design.

## R1-F2 A migration killed during its backup copy leaves the database permanently unwritable, reported as corrupt

| Field | Value |
|---|---|
| Severity | blocker |
| Status | confirmed |
| Requirement | STO-253 step 3 and Review Focus 5 (a crash during migration must leave a database that the next write-open finishes); STO-288 (`STO_DB_CORRUPT` only for `SQLITE_CORRUPT` or `SQLITE_NOTADB` on the corpus database itself, pointing to `doctor` and snapshot restore) |
| Where | `src/retrellysrag/storage/migrate.py:413-434` (`_backup`: `temp = ...bak.tmp`, `private_file(temp)`, `sqlite3.connect(temp)`, `source.backup(target)`) |

**Scenario.** A corpus of several GB is opened for writing after a plugin update, and the backup copy takes seconds to minutes. The host kills the server during the copy (a session ends, or a user kills a "hung" start). `migrations-backup/corpus.db.v<N>.bak.tmp` is left holding a partial copy. Each later write-open runs `_backup` again into the same temporary path. SQLite's backup into that partial file fails with "file is not a database", and `translate` turns this into `STO_DB_CORRUPT`, logged at error. The corpus is healthy, but nothing can write it, migrate it or run its jobs. The hint tells the user to run `doctor` and restore from a snapshot, which loses every change since the snapshot. The same applies to `registry.db` (`backups/registry.db.v<N>.bak.tmp`), which would stop every process from starting.

`doctor` would list the file as `leftover_tmp` (`maintenance.py:282-301`), but `collect_tmp` (STO-279) does not look in `migrations-backup/` or `backups/`, so no tool removes it.

**Evidence.** A probe migrated a database to version 1, left a partial backup (the first half of the real file, plus 100 bytes) or random bytes at `bak/corpus.db.v1.bak.tmp`, added script 0002 and opened the database for writing. Both cases gave `STO_DB_CORRUPT`, and the temporary file remained.

**Suggested fix.** In `_backup`, unlink any existing temporary file before `private_file(temp)`, or write to a unique name such as `<final>.<uuid>.tmp`. Do not translate an error that comes from the backup's target into `STO_DB_CORRUPT` for the source. Add a test that leaves a partial temporary file and then migrates.

## R1-F3 Writes of a superseded holder still commit after the successor holds the lease

| Field | Value |
|---|---|
| Severity | major |
| Status | confirmed |
| Requirement | STO-195 ("After a successor holds the lease, every write of the old holder that carries a `lease_generation` check affects zero rows", and its test "stalls a holder in the middle of a unit"); STO-053 and STO-190 (only the holder writes corpus content) |
| Where | `jobs.py:325-366` (the checkpoint fence compares only with the job row); `src/retrellysrag/storage/corpus.py:237-241` (lease verified before `BEGIN IMMEDIATE`, never inside); `src/retrellysrag/storage/lease.py:403-425` (`_verify` refreshes `last_confirmed` from a row whose heartbeat has lapsed, then trusts it for `RECHECK_AFTER_S = 0.5` s); `src/retrellysrag/storage/originals.py:230-261` (purge has no SQL fence at all) |

**Scenario (a): a stall inside a transaction.** Holder A stalls inside a checkpoint transaction and holds the corpus write lock. B takes over by lapse (the registry only), so B holds the lease. B's step 6 `requeue_orphaned` then waits for A's write lock, for up to 4 × 30 s. When A resumes, its fenced `UPDATE jobs ... WHERE lease_generation = 1` still matches, because B's recovery has not committed. A's unit data, checkpoint row and epoch raise all commit after B became holder. In M1 this order matters more: STO-061 has A append to the vector file after that commit, which is after B's step 6 tombstoning and file clean-up (STO-115, STO-116), on a file only B may write (STO-230).

**Scenario (b): a lapsed row.** A's heartbeat thread is stuck (for example, the registry is busy for longer than `lapse_s`, since a single beat can wait 4 × 30 s). A's main thread keeps writing. Each verify re-reads the row, finds A still named (lapsed but not yet replaced), and refreshes `last_confirmed`. B then takes over, and A's next content write within 0.5 s passes without a look. `purge` has no other fence. It verifies once before it deletes files, and `write()` verifies again only before `BEGIN IMMEDIATE`, which may then wait for minutes.

**Evidence.**

- Probe (a). Child A ran `checkpoint` with a slow `apply`, and the test suspended A inside it. B, on a thread in the test process with a `requeue_orphaned` hook, took over. The registry row showed `(B, 2, acquired_at 06:50:05.850Z)`. Then A was resumed. A's answer was `{'result': 'ok', 'at': '06:50:06.419Z'}`. `job_checkpoints` held `('u1', '06:50:06.418Z')`, `sources` held A's row, and B's recovery ran at 06:50:06.473Z (job `queued`, `crash_resumes` 1).
- Probe (b). A was in-process with its heartbeat thread stopped and verified every 0.3 s for 3.6 s. B (a child) then acquired generation 2 by lapse. A's `write(content=True)` with its generation 1 token then committed a `sources` row.
- Test gap. `test_stalled_holder_writes_nothing_after_takeover__STO_195` suspends A only between units, outside any transaction, so it cannot see either path.

**Suggested fix.**

- Use the corpus-side fence of R1-F1 for every lease-carrying write, including content writes such as `purge`.
- In `_verify`, do not treat a row whose heartbeat is older than `lapse_s` minus a margin as confirmed.
- Verify inside the transaction, after `BEGIN IMMEDIATE`.
- Extend the STO-195 test to stall the holder inside `apply`.

## R1-F4 An error from `finish` or `requeue` leaves the job running under its own live holder and blocks the corpus

| Field | Value |
|---|---|
| Severity | major |
| Status | confirmed |
| Requirement | STO-161 (at most `max_running_jobs` run; a holder must keep claiming); STO-164 (the runner sets the state); STO-166 (only a crash returns a job through recovery); MST-033 |
| Where | `worker.py:416-437` (only `LeaseLost` is caught around `queue.finish` and `queue.requeue`); `worker.py:457-464` (`run` logs a `RagError` and continues) |

**Scenario.** A handler returns. `queue.finish` raises `STO_DB_BUSY` (the corpus write lock was held for more than about 2 min) or `STO_DISK_FULL`, which is the likely case when a disk fills during a job. The error escapes `_run`. The `cpu-heavy` slot is released, but the job stays `running` at the holder's own generation. `run()` logs and continues. On every tick `claim_next` returns None because one job is `running`, so the corpus queue is blocked for as long as this process holds the lease. On release, `_on_release` requeues the job without counting a crash. If the process dies first, the next holder counts it as a crash. With a full disk, the job loops through recovery into `STO_JOB_CRASH_LOOP`.

**Evidence.** A probe patched `SqliteJobQueue.finish` to raise `STO_DB_BUSY` once and ran an in-process `run_worker`. Five seconds later: `j1 running 1`, `j2 queued`.

**Suggested fix.** In `_run`, catch a `RagError` from `finish` or `requeue`. Retry it on later ticks: keep the outcome in memory, keep the slot released, and do not claim anything new. Alternatively, give up the lease after logging, so recovery runs. `STO_DISK_FULL` should take the R1-F5 path. Add a test.

## R1-F5 STO-288: a job hit by a full disk is failed, not paused with reason `disk`

| Field | Value |
|---|---|
| Severity | major |
| Status | confirmed |
| Requirement | STO-288 ("a job in progress is paused with `pause_reason = 'disk'` and does not retry until `resume`"; M0 per spec 02 section 21) |
| Where | `worker.py:408-409` (`except RagError` turns every code into `failed`); there is no `pause_reason = 'disk'` write anywhere in `src/` (only the CHECK in `migrations/corpus/0001_base.sql:306`) |

**Scenario.** A checkpoint raises `STO_DISK_FULL`. The job ends `failed`, which is final (STO-164), so the user cannot `resume` it after freeing space, and its unfinished work is lost. If `finish` also fails on the full disk, R1-F4 follows.

**Evidence.**

- A probe handler raised `make_error("STO_DISK_FULL")`. The job ended `failed`, with `pause_reason` None and `error_code` `STO_DISK_FULL`.
- The plan maps STO-288 only to `test_sqlite.py::test_disk_full_and_corrupt__STO_288` (plan line 1254), so the job part has no test.

**Suggested fix.** In `_run`, map `STO_DISK_FULL` from a handler or a checkpoint to `finish(..., "paused", pause_reason="disk")`, retrying later if that write also fails (R1-F4). Add a test traced to STO-288.

## R1-F6 A cancel or pause request survives recovery and preemption; the job is claimed and runs again

| Field | Value |
|---|---|
| Severity | minor |
| Status | confirmed |
| Requirement | STO-164 ("A `queued` job becomes `paused` or `cancelled` at once"); D-058 (a denial cancels the waiting job) |
| Where | `jobs.py:449-481` and `jobs.py:396-407` (back to `queued` with `control` unchanged); `jobs.py:297-323` (`claim_next` ignores `control`) |

**Scenario.** A job's unit kills the worker before its first checkpoint. The user cancels the job, but it is `running` (its holder is dead), so only `control = 'cancel'` is set. Recovery returns it to `queued` with `control = 'cancel'`, and the next claim runs the deadly unit again. The cancel never takes effect: after three crashes the job ends `failed` with `STO_JOB_CRASH_LOOP`, not `cancelled`. A pause request behaves the same way, costing one more unit.

**Evidence.** A probe claimed a job at generation 1, called `set_control(cancel)`, then ran `requeue_orphaned` at generation 2. The job was `queued` with `control` `cancel`, and `claim_next` returned it again.

**Suggested fix.** When recovery or `requeue` returns a job to `queued` with a pending control, apply the control at once (`cancelled` with a run report, or `paused`). Alternatively, make `claim_next` skip jobs that carry a control.

## R1-F7 Preemption for a higher-priority job that cannot be claimed preempts and reclaims at every unit

| Field | Value |
|---|---|
| Severity | minor |
| Status | confirmed |
| Requirement | STO-165 (preempt only so the higher job can run); STO-163 (a `cpu-heavy` job with no slot stays queued and the claim skips it) |
| Where | `jobs.py:380-394` (`should_preempt` ignores slot availability, and ignores whether the worker has a handler for the job's kind) |

**Scenario.** Corpus A runs a `free` job at priority 0. A `cpu-heavy` job at priority 10 is queued there while another process holds the only machine-wide slot. At each checkpoint the free job is preempted, then reclaimed by `claim_next(skip_cpu_heavy=True)`. The handler restarts for every unit (any set-up cost is repeated), each cycle costs two extra write transactions, and `attempts` climbs without bound.

**Evidence.** A probe ran five rounds of `should_preempt` (true), `requeue` and `claim_next(skip_cpu_heavy=True)`. It reclaimed the same job each time, with `attempts` 2, 3, 4, 5, 6.

**Suggested fix.** Pass `skip_cpu_heavy`, or the slot state, and the handled kinds into `should_preempt`, so it only counts jobs the next claim could take.

## R1-F8 The worker claims jobs of kinds it has no handler for and fails them permanently

| Field | Value |
|---|---|
| Severity | minor |
| Status | confirmed |
| Requirement | MST-033 ("A job ... resumes when a worker next holds the lease"); STO-164 (`failed` is final) |
| Where | `worker.py:368-389` (`claim_next` has no filter on kind) and `worker.py:398-400` (no handler means `failed`) |

**Scenario.** A `retrellys worker` from the previous plugin version is still running a long build (D-029) when an updated server enqueues a job of a new kind. The schema is unchanged, so STO-056 does not stop the old worker. The old worker claims the new job and finishes it `failed`, permanently. The `_has_work` gate filters by kind, but the claim does not.

**Evidence.** A probe ran `run_worker` with `kinds={count_units, crash_after}` and an `embed_v2` job at priority 5. The job ended `failed` with no error code, and the known job succeeded.

**Suggested fix.** Add `kind IN (...)` to the claim's subquery and to `should_preempt`. Leave other kinds queued.

## R1-F9 A table-rebuild migration cannot run under the runner: foreign keys are forced on inside the script transaction

| Field | Value |
|---|---|
| Severity | minor |
| Status | confirmed |
| Requirement | STO-251 and STO-253 (numbered forward-only scripts applied automatically; a failing script raises `STO_MIGRATION_FAILED`). SQLite's documented table-rebuild procedure needs `foreign_keys = OFF` outside the transaction. |
| Where | `src/retrellysrag/storage/sqlite.py:178` (`foreign_keys = ON` on every connection, including the migration connection); `migrate.py:374-409` (the script runs inside `BEGIN IMMEDIATE`, where `PRAGMA foreign_keys` has no effect) |

**Scenario.** A later migration has to rebuild a parent table, for example `jobs` to widen the `pause_reason` CHECK or the state list, or `sources` or `source_versions`. The `DROP TABLE` of the parent runs an implicit `DELETE`. Child rows (`job_checkpoints`, `run_reports`, and so on) break the foreign key, and the script fails on every corpus that has rows. There is no way to write the migration correctly under this runner. M0 supports only `.sql` scripts, and the `.py` form is not implemented.

**Evidence.** A probe migration 0002 (create `parent_new`, copy, drop `parent`, rename) on a database whose `child` row references `parent` failed with `STO_MIGRATION_FAILED`, reason `IntegrityError('FOREIGN KEY constraint failed')`. The same script run by hand with `foreign_keys = OFF` succeeded, with `foreign_key_check` returning `[]` and the child row kept.

**Suggested fix.** Let a script declare `-- foreign_keys: off`. For such a script the runner turns foreign keys off before `BEGIN`, runs `PRAGMA foreign_key_check` before `COMMIT`, refuses to commit on any violation, and turns foreign keys back on. Add a fixture migration test.

## R1-F10 `read()` on a write-mode store accepts writes, bypassing the lease check and the epoch guard

| Field | Value |
|---|---|
| Severity | minor |
| Status | confirmed |
| Requirement | STO-051 ("A read transaction is never upgraded to a write"); STO-053; MST-123 and STO-151 (a visible change raises the epoch) |
| Where | `corpus.py:218-224` (`read()` uses the write connection, which has no `query_only`); `ReadTxn.execute` is public within the package (`corpus.py:112-116`) |

**Scenario.** A caller (in M1, the engine or a maintenance primitive) runs a statement through `store.read()` on a write store. SQLite upgrades the deferred transaction, and the row commits with no lease and no epoch raise. Readers keep serving cached results (STO-153).

The test `test_write_transaction_rules__STO_051` checks only a `query_only` read connection (`test_sqlite.py:126-132`), where the write fails because of `query_only`. It would pass even if read transactions could be upgraded.

**Evidence.** A probe inserted a `sources` row inside `store.read()` on a write store. The row was committed, and the epoch stayed at 1.

**Suggested fix.** Have `read()` set `PRAGMA query_only = ON` for its duration on a write connection, or have `ReadTxn` refuse statements that are not SELECT. Test it on a write-mode store.

## R1-F11 Every content write is exempt from the 1 s write bound

| Field | Value |
|---|---|
| Severity | minor |
| Status | confirmed |
| Requirement | STO-051 (only the document commit, change propagation and the swaps of STO-113 and STO-283 are exempt; any other write over 1 s is logged at warning with its name); STO-289 |
| Where | `corpus.py:240` (`bound = math.inf if content else WRITE_BOUND_S`) |

**Scenario.** A job checkpoint, for example an embedding batch (STO-104) or a `purge`, holds the corpus write lock for several seconds. Every enqueue, control request and no-wait write from other processes waits meanwhile, and nothing is logged.

**Evidence.** A probe ran a checkpoint with a 1.5 s `apply`. No warning named `job.checkpoint`.

**Suggested fix.** Exempt only callers that declare themselves a document commit, a propagation or a swap, for example with a `bound_s` or `exempt=` parameter on `write()`.

## R1-F12 After a lost registry, a generation can repeat, and a stale `finish` lands on the new holder's job

| Field | Value |
|---|---|
| Severity | minor |
| Status | confirmed (registry loss simulated by deleting the `worker_leases` row) |
| Requirement | STO-196 ("acquire writes a higher number than any previous holder or job holds"); STO-190 step 3 (no row: 1 plus the highest `jobs.lease_generation`) |
| Where | `jobs.py:396-407`, `jobs.py:409-447` and `jobs.py:449-481` set `lease_generation` to NULL on requeue, pause and recovery; `jobs.py:593-612` deletes finished jobs; `lease.py:192-195` and `lease.py:309-318` compute the new number from the jobs that remain |

**Scenario.** Generations up to 4 were used, and a finished job keeps 4. A holds generation 5 and stalls with job J running. B (generation 6) recovers J, claims it, and is then preempted or yields, so J's generation becomes NULL. Then `registry.db` is lost and rediscovered (STO-033). The next acquire computes `1 + max = 5`, a number A still holds. A's `finish` and `requeue` are fenced only by `lease_generation = 5`, so they act on C's job.

**Evidence.** In a probe the new holder got generation 5 and claimed J. `finish(LeaseToken(A, 5), J, "failed")` then succeeded, and J became `failed`.

**Suggested fix.** Keep a monotonic `lease_generation` high-water value in `corpus_meta` and use it in step 3 (with R1-F1, the same row can serve as the fence). Note in STO-190 that "set while running" makes `jobs` alone an insufficient source.

## Checked and sound

| Area | What was checked |
|---|---|
| OS lock (Task 7) | `filelock` 4.2.10 `FileLock` with `fallback_to_soft=False` and `preserve_lock_file=True`: no soft lock, and no unlink on release on Windows. One `OsLock` per path per process through `lock_for`, with a mutex. `worker.lock` is never opened outside the library, and the race test's spy confirms it on POSIX. A Unix lock file opened without `O_TRUNC` and the `st_nlink == 0` check are in the library. |
| Durable writes | `fsync_file` uses `F_FULLFSYNC` on macOS and falls back on `EINVAL`. `replace_with_retry` retries only `PermissionError`, up to 5 times with 50 to 200 ms delays. |
| Acquire steps 1 to 5 | The step 3 and step 5 registry decisions run in `BEGIN IMMEDIATE` and re-read the row, so two racers cannot both write. The no-row generation is read before the transaction. `held_elsewhere` is returned for a null holder while the lock is held (step 4), as the spec says. The heartbeat finds zero rows and then marks the lease lost and frees the lock. Lost leases are keyed by (corpus, generation), so a late beat of an old thread cannot mark a newer hold lost. The release keeps the generation, and the row is deleted only by `delete_corpus`. |
| Checkpoint atomicity | Fenced progress, unit data, checkpoint row and epoch raise commit in one transaction or not at all (see the R1-F3 probe). A repeated unit key changes nothing. Checkpoints are deleted only on `succeeded`. |
| Crash-loop counting | Only `requeue_orphaned` adds to `crash_resumes`. Preemption, release (`_on_release` requeues only the token's own generation) and pause do not. The third recovery fails the job with a run report. |
| Slots | Every exit from `_claim_and_run` releases the slot (`finally`), including a lost lease, preemption, yield and a raised error. The OS frees the slot when a process dies. `try_take` never waits. A second slot object in the same process sees a held slot as taken. |
| Epoch | `bump_epoch` runs inside the caller's transaction and only once per transaction, keeping the first reason. `set_epoch_above` computes `max(current, old) + 1`. The guard on visible changes rolls back a commit without a raise for the 8 tables the plan lists. Job, lease and dead-letter writes raise no epoch. |
| SQLite layer | Every setting of the section 4 table is applied in one function. `BEGIN IMMEDIATE` with 3 retries, then `STO_DB_BUSY` logged at warning. `-wal` and `-shm` are never touched. Full and corrupt errors are mapped. The schema version is checked in every write transaction. TRUNCATE uses `busy_timeout` 0 and is retried at the next tick. |
| Migrations | Each script, `schema_migrations`, `<kind>_meta` and `user_version` commit together in one `executescript` transaction (`PRAGMA user_version` is transactional). A kill between scripts resumes from the last committed version. `migrate.lock` uses the same OS lock together with a per-process thread lock. The version is re-read after waiting. A read-only open never migrates. `_rotate_backups` runs only after success. |
| Originals | Write to `tmp/`, flush and full fsync, replace with retry, fsync of the fan-out directory. `ENOSPC` removes the temporary file and raises `STO_DISK_FULL`. `record` refuses a file that does not exist (STO-061). The files-then-rows order of purge, which conflicts with STO-061, is already raised to the owner (kickoff, Task 15 row) and is not repeated here. |
| Registry | Each operation uses its own short connection. Create writes the directory and database before the row. Delete removes the directory, then deletes the row and its lease row in one transaction. |
