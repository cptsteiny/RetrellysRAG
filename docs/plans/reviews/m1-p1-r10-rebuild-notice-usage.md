# M1 P1 review R10: rebuilds, epoch noticing, disk usage

Unit: Task 21 (commit 9979eb0, with the `worker.py` patch applied in that commit), Task 23
(0f5fe75), Task 24 (1244562), and the macOS CI fix with RF11-N2 (48ba9ef). Plan
`docs/plans/2026-11-29-m1-p1-storage-core.md`, review-unit table row R10. Reviewer:
`code-reviewer`, adversarial.

Standard: the committed spec text (`git show HEAD:docs/specs/02-storage.md`) and the decision
log. The uncommitted end-of-P1 clarifications in `docs/specs/` were read too; none of them
touches STO-051, STO-155, STO-165 or STO-282, so no finding below changes with them. Where they
matter they are named (RF11-N2's "never decreases" rule and the bm25 drift, both now written
into the draft of spec 02).

Probes lived in `tests/_review_r10/` (deleted after the review). No worktree was needed: every
probe was against code at HEAD, and the defects they show are in that code.

Numbering: R10-Fn must-fix, R10-Nn minor.

## R10-F1: the worker loop never follows a relocation; after `set_corpus_path` it serves the old database for good

| Field | Content |
|---|---|
| ID | R10-F1 |
| Severity | major |
| Status | confirmed (two probes) |
| Requirement | STO-155 ("A process that sees that reason re-reads the registry row, closes its connections and mapped files, and opens the corpus at the new path"), STO-191, STO-197; plan Task 23 ("relocation under the lease") |
| Where | `src/retrellysrag/storage/worker.py:503-529` (`_refresh` adds a corpus only when its uid is new, line 514, and never compares the path); `worker.py:544-558` (`_has_work` reads `state.store`, the old path); `worker.py:678` (`claim_next` on the old store's queue); `lease.py` `_become_holder` (opens the registry's current path) |
| Scenario | A worker process runs with the corpus open at A. P5's move or restore (OPS-161, OPS-162) takes the lease, copies the corpus to B, calls `set_corpus_path(uid, B, lease=...)` and releases. (1) A job enqueued afterwards (at B, where every other process now opens the corpus) is never run: `_has_work` looks at A's `jobs` table. (2) A job already queued at A with a later `not_before` makes the worker acquire: step 6 raises **B's** fence (the registry path), then the claim on **A** is refused by A's equality fence (`fenced write refused ... write=job.claim generation=2 stored=1`), `LeaseLost`, the lease is given up, and the next election poll takes it again. The worker churns the lease once per poll for as long as it lives, raising B's fence generation each time, running every step 6 hook on B each time, and logging two warnings per poll; nothing of the corpus is ever served until the process restarts. |
| Evidence | Probe 1 (`test_probe_worker_follows_relocation`): job enqueued at B with the worker running: `job state at B after 10 s: queued`, handler never called. Probe 2 (`test_probe_worker_writes_the_old_database_after_relocation`, election poll 1 s): log shows generations 2, 3, 4, 5, 6, 7 acquired and lost in about 6 s, each with `fenced write refused ... write=job.claim`, handler never run. The fence equality (STO-197) keeps A from being written, so there is no data loss; the defect is a dead corpus and lease churn. Task 23 wired relocation only into `CorpusHandles` (read stores); the plan never names the worker, which is the other long-lived process holding connections. |
| Suggested fix | Have the worker notice relocation: compare `registry.get_corpus(uid).path` with `state.record.path` in `_refresh` (and on a `LeaseLost` from a claim), and when they differ release, close and reopen the corpus store and queue at the new path; or check the epoch row (`last_reason = 'relocated'`) of the worker's store at each step. Add a worker test of a relocation while the loop runs, for both orders above. P6's server needs the same rule for its lease-holding stores. |

## R10-N1: preemption counts a `rebuild_vector_file` job the claim will not take

| Field | Content |
|---|---|
| ID | R10-N1 |
| Severity | minor (latent: no P1 job has a priority below `PRIORITY_BACKGROUND`) |
| Status | confirmed by exact reasoning |
| Requirement | STO-165 ("a `queued` job of higher `priority` exists that the next claim could take (it passes the claim's filters of STO-161 with this process's slot state and handled kinds)"), STO-111, RR-5 |
| Where | `src/retrellysrag/storage/worker.py:840` (`JobContext(..., kinds=tuple(self.kinds))`) against `worker.py:673` (the claim leaves `rebuild_vector_file` out while `file_writes_allowed` is false) |
| Scenario | A holder without `worker.lock` runs a job of priority below -10 (a later phase's backfill, or any job a user lowers) while a `rebuild_vector_file` job (priority -10) is queued. At each checkpoint `should_preempt(kinds=self.kinds)` finds the vector job, so the running job is requeued; the next claim filters the vector kind out and claims the same job again. One requeue and one claim per unit, for as long as the lock is elsewhere. |
| Evidence | `stop_reason` passes `self.kinds` (the context's kinds) to `should_preempt`; the worker builds the context with every kind it handles, not with the filtered claim kinds. |
| Suggested fix | Compute the handled kinds once per claim (the filtered tuple) and pass the same filter to `should_preempt` (re-evaluated at each checkpoint, since the lock can be taken mid-job). |

## R10-N2: a failed last step of `set_corpus_path` cannot be repaired, so long-lived readers stay on the old files

| Field | Content |
|---|---|
| ID | R10-N2 |
| Severity | minor |
| Status | confirmed by exact reasoning |
| Requirement | STO-155, D-020 (superseded or deleted content never appears as current evidence); plan Task 23 ("If the old database cannot be written, the registry already names the new path; the error is raised to the caller") |
| Where | `src/retrellysrag/storage/registry.py:404` (the record is read from the registry at entry), `:421` (registry update), `:426-428` (the `relocated` raise on `record.path`) |
| Scenario | The registry update commits, then the `relocated` raise on A fails (A read-only, disk full, a crash between the two). The plan says the caller reports it, but the caller has no way to finish: a second `set_corpus_path(uid, B)` reads the record as B and raises `relocated` on B, never on A. Every process that already has A open (a P4 server's `CorpusHandles`, Task 18's mapped files) keeps answering from A until it restarts, while ingestion goes to B, so content removed at B is still served as current from A. |
| Evidence | Line 404 reads the row before line 421 changes it; nothing else writes `relocated` to a database that is no longer the registry's path. |
| Suggested fix | Give the caller a repair path: an internal `mark_relocated(old_path, lease)` that P5 retries (or P5 records the old path in its operation state and retries the raise), with a test that makes A unwritable after the fence check. Task 23's report already lists the missing test (open point 2). |

## R10-N3: `CorpusHandles.close()` leaves the stores of threads that have ended open

| Field | Content |
|---|---|
| ID | R10-N3 |
| Severity | minor |
| Status | confirmed (probe) |
| Requirement | STO-155 ("closes its connections"); plan Task 23 `CorpusHandles.close`; Windows directory handles (Task 23 open point 4) |
| Where | `src/retrellysrag/storage/notice.py:192-207` (`close` pops only `slot.idle[me]`), `:233-241` (an idle store is kept per thread ident), `:243-250` |
| Scenario | A reading on a worker thread leaves an idle store under that thread's ident; the thread ends (a request thread, a resized pool). Neither `close()` from the main thread nor any other thread can close it, and a retired slot's store is closed only by a reading on the same ident. The connection stays open for the life of the process: on Windows the old corpus directory cannot be removed or renamed (OPS-161 step 10, OPS-162's directory swap, `delete_corpus` in the same process), and on every system it holds file descriptors and the old `-wal`/`-shm`. |
| Evidence | Probe `test_probe_close_leaves_a_dead_threads_store_open`: after the reading thread ended and `handles.close()` ran on the main thread, `stores still open after close(): 1 [True]`. A second probe showed that a new thread that happens to reuse the ident gets the old store and uses it without error (`sqlite3` checks the ident, not the OS thread), so there is no crash, only the leak. |
| Suggested fix | Open read stores with `check_same_thread=False` (the module serialises its own use per store and SQLite is in serialized mode) so `close()` and retirement can close any idle store; or keep stores in a `threading.local` with a finalizer. Add the probe as a test. |

## R10-N4: `collect_orphans` deletes originals files inside a write transaction, with the retry sleeps

| Field | Content |
|---|---|
| ID | R10-N4 |
| Severity | minor |
| Status | confirmed by exact reasoning |
| Requirement | STO-051 ("No write transaction spans a model call, parse, network request or file copy: file work happens first and the transaction records the result"; 1 s bound outside the exempt writes) |
| Where | `src/retrellysrag/storage/maintenance.py:849-853` (`with store.write(name="orphans.originals", lease=lease)` around `_delete_with_retry`, which sleeps up to 5 times 0.05 to 0.2 s) |
| Scenario | An unreferenced object held open by a scanner (Windows sharing error): each such object holds the corpus write lock for up to about 1 s plus the unlink attempts, once per collection; with several such files every other writer of the corpus (an ingestion commit of the same holder's next job, a settings write from the CLI) waits behind them. Task 21's deviation 8 chose this to close a check-then-delete window, but only the holder writes `originals` rows and its jobs run one at a time, so that window does not exist. |
| Evidence | Code as cited; the job holds no other transaction meanwhile. |
| Suggested fix | Decide in a short fenced read or write (check the row, commit), then delete outside the transaction; or keep the check inside but move the retry loop out. If the in-transaction form is kept, state it as an STO-051 exception in spec 02. |

## R10-N5: `collect_orphans` does not collect what `collect_tmp` collects (spec text versus code)

| Field | Content |
|---|---|
| ID | R10-N5 |
| Severity | minor (wording) |
| Status | confirmed |
| Requirement | STO-282 ("then deletes: the files of `collect_tmp` (STO-279)"); STO-279 (the data home's `tmp/` and every corpus's `tmp/`) |
| Where | `src/retrellysrag/storage/maintenance.py` `collect_corpus_orphans`, the `_collect_files(_corpus_tmp_candidates(record), ...)` call; Task 21 report deviation 7 |
| Scenario | `collect_orphans` of corpus X removes only X's temporary files; the data home's `tmp/` is collected only at a lease start (M0's hook). A `doctor` or maintenance run that relies on `collect_orphans` to free the data home's `tmp/` (as STO-282 reads) frees nothing there. |
| Evidence | Deviation stated in the report; the spec text was not changed, and the uncommitted spec 02 draft does not change STO-282. |
| Suggested fix | Reword STO-282 to "the corpus's files of `collect_tmp`" in the end-of-P1 clarification, or call the data-home part as well. |

## R10-N6: a lost lease's `worker.lock` is not freed while the lease mutex is busy (unverified)

| Field | Content |
|---|---|
| ID | R10-N6 |
| Severity | minor |
| Status | unverified |
| Requirement | STO-195, STO-111 ("Every path that frees `worker.lock` ...") |
| Where | `src/retrellysrag/storage/lease.py:833-856` (`_mark_lost` takes `_mutex` without waiting) and `:701-719` (`_heartbeat_loop` tries once more in `finally`, then exits) |
| Scenario | One `WorkerLease` serves several corpora (the worker, P6's server). The heartbeat of corpus X finds its lease lost while another thread holds `_mutex` in `try_acquire` of corpus Y (step 6 retries `STO_DB_BUSY` at heartbeat intervals). Both tries fail, the heartbeat thread exits, and X's `worker.lock` stays held until the runner's next `_step` for X (worker) or the next write or release under X's token (server). Meanwhile X's successor cannot write vector files and serves from the delta. Not a stall of the give-up path itself, but a give-up that does not happen. |
| Evidence | Code reading only; R5 area. Settled by a test that holds `_mutex` on another thread while a lease is lost and asserts the lock is freed within a heartbeat. |
| Suggested fix | Let the heartbeat thread retry the drop at its interval until it succeeds or the hold is dropped, instead of exiting after two non-blocking tries. |

## On the macOS CI fix (48ba9ef): can A's give-up path stall?

Judgement: **not indefinitely, by code reading**. The path `_heartbeat_loop` -> `_mark_lost` ->
`_drop` -> `_free_lock` -> `hold_writes_for_release` has two waits:

1. `_release_row`, a registry write: bounded by the busy budget (about 121 s at the default
   30 s busy timeout, STO-055 as drafted). In the test nothing but B's one-statement heartbeats
   writes the registry, so this wait is milliseconds.
2. The per-corpus file-write lock (`vecfile.write_lock`): held by the runner only inside one
   mutation step. No mutation step calls into the lease except `os_lock_held` (which takes only
   `_holds_lock`, never held by the heartbeat while it waits), none takes the lease `_mutex`
   (which the heartbeat holds during the drop), and none waits on another thread. So the wait
   ends when the step ends. In the test the step ends right after `go`, and `appended` printed
   in CI shows the runner did leave it.

What can delay the free is a long step (an append of the whole delta is one step, STO-111) or
R10-N6's skipped give-up, neither of which applies to the test's one-corpus child. So the code
does not explain four of four macOS failures either; the report is right that the root cause
is unproven. The changed test is sound: it no longer depends on which of two contenders wins,
it still fails (after 30 s) if A never frees `worker.lock`, and its failure message now carries
A's stacks (POSIX). It keeps STO-343 and STO-195 covered. The open question stays open until
CI runs again (CI is paused); when it does, a macOS failure here should be read from the dump
before anything else is changed.

RF11-N2: `_append` and `_tombstone` now write `max(counters under the lock, epoch read before)`;
both inputs are epochs SQLite has had, so the value never exceeds SQLite's current epoch and the
"file ahead of SQLite" check is unaffected. The other counter writes are a new file's header
(`_rebuild`, a new generation, not a move back) and the invalidation (`seq` only). Sound; the
uncommitted spec 02 draft states the rule ("It never decreases") in STO-111.

## Checked and found sound

- **Keyword rebuild (Task 21).** Round-numbered unit keys survive the checkpoint's own key insert
  after a start-over (`_round_of`, `start_over` writing `r<n+1>:start`); a resumed job picks the
  highest started round; a changed `rebuild_batch_ids` between runs is caught by the
  `covered_upto != follows` check and restarts the round instead of skipping ranges; a row
  missing at a unit or at the swap starts over in that transaction; the swap's own
  `txn.epoch is None` check covers the DDL the guard cannot see; dual writes use the row's
  options (`keyword.add`, `table="rebuild"` and the live path); artifact and chunk ranges and the
  dual-write rule meet with no gap; no trigger references `chunk_fts`, so the drop and rename
  cannot break a trigger. A 10,000-id unit (the default batch) of 10,000 short chunks with
  trigram on committed in 0.22 s on the Mac, no STO-051 warning (probe; the CPU baseline was
  not measured). bm25 drift after replaced rows: real, ranking-neutral in the test, now written
  as a known property and open point 21 in the spec 02 draft; not a defect of this unit.
- **Vector jobs and the claim (RR-5).** With `file_writes_allowed` false the kind is left out of
  the claim, `_has_work` still sees the job but the claim returns nothing and the loop waits a
  tick (no spin; the 243-claims-in-3-s defect is gone); `FileWritesStopped` and the post-sync
  check become `JobStopped("preempt")`, a requeue with no failure.
- **Lease-start hooks.** Order `[recover_moved, collect_tmp, passive, keyword_checks]` and
  `on_os_lock = [vector_file_checks]`; `_guarded` swallows only `RagError` other than
  `STO_DB_CORRUPT`, and `LeaseLost` (not a `RagError`) propagates; the runner-side
  `run_due_os_lock_hooks` sits inside `_step`'s `except LeaseLost` and inside handlers, and
  `STO_DB_CORRUPT` from it reaches `run()`'s halt. Hooks that open their own store at a
  checkpoint run after the unit committed, so they never wait on the handler's connection.
- **Nothing live deleted.** `collect_tmp` skips `purge-*` in a corpus's `tmp/` and every
  `*.vec.*.tmp` (the rebuild's own name pattern is the only `.tmp` vecfile makes in
  `vectors/`); `sweep_below_current` touches only generations below the committed current one;
  `recover_moved` runs first in `collect_orphans` and at acquire.
- **Epoch watch (Task 23).** One statement per check; an older snapshot changes nothing; callbacks
  outside the watch lock with the state already updated; the `_check_lock` serialises the
  retired test, the check and a retirement within one `CorpusHandles`, closing the race the
  implementer found; `set_corpus_path` order (fence check on a report-only open, registry
  update, `relocated` raise last, fenced) is right, and raising first would lose the notice.
- **Usage (Task 24).** Both functions read in one read transaction (the deterministic mid-read
  test proves it); the reclaimable parts are disjoint (retired spaces apart from old
  generations and orphans); free pages are outside the categories; `_has_dbstat` catches the
  raw `sqlite3.OperationalError` that `ReadTxn.query` raises; the estimate branch skips virtual
  tables and scales to the pages in use.
- **Tests.** The four new files pass on 3.13 (60 passed, 59 s). Timing waits use `wait_for` with
  30 s; the 2 s and 3 s sleeps are only under negative assertions. Windows branches (held file
  for a real sharing error, the `hold` child mapping a leftover) are written without skips and
  look correct by reading (CPython opens files without `FILE_SHARE_DELETE`), but have never run:
  CI is paused, so Windows and Linux evidence is still missing for this whole unit.

## Audit


Coordinator, 2026-12-04.

| Finding | Outcome |
|---|---|
| R10-F1 worker never follows a relocation | Fix now, FB-14 (worker reopens its store when the registry path changes). P6 planning: the server needs the same rule |
| R10-N1 preemption counts kinds the claim excludes | Fix now, FB-14 |
| R10-N2 `set_corpus_path` last step not repairable | Fix now, FB-14 (after the STO_DB_READONLY fix lands in registry.py, or as a patch) |
| R10-N3 `CorpusHandles.close()` misses stores of ended threads (Windows directory lock) | FB-14: fix if sqlite3's thread rules allow, else a documented limit; Task 23's open point on Windows handles is judged with it |
| R10-N4 `collect_orphans` deletes files inside a write transaction (STO-051) | Fix now, FB-14 |
| R10-N5 STO-282 text vs code (`collect_orphans` removes only the corpus's own temporaries) | Spec wording: added to the end-of-P1 spec clarification fixes |
| R10-N6 heartbeat gives up on a busy lease mutex after two tries | FB-14 verifies; fix if real |
| 48ba9ef give-up path | No stall found by reading; root cause of the four macOS CI failures stays unproven. The changed test still fails if A never frees the lock and now dumps A's stacks. Re-check on the first CI run after the owner's go-ahead |

R10 closes after a short re-review of FB-14.
