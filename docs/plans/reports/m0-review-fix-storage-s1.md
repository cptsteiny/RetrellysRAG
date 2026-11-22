# M0 review fixes, storage unit S1: corpus fence, jobs, worker, corpus store

Fixes for the audited findings R1-F1, F3, F4, F5, F6, F7, F8, F10, F11, F12 of
`docs/plans/reviews/m0-r1-storage-concurrency.md` and R3-F1, F3, F11, F15 of
`docs/plans/reviews/m0-r3-test-quality.md`, against the re-approved spec 02 (STO-053, STO-143,
STO-151, STO-161 to STO-168, STO-190 to STO-198, acquire steps 1 to 6, Release, Heartbeat). Each
test was written first and run against the old code. Nothing is committed.

The base corpus migration `storage/migrations/corpus/0001_base.sql` was amended in place to
insert the fence row (`lease_generation`, `0`). M0 is unreleased and only test databases exist;
a `corpus.db` made before this change would now be refused by the script-hash check of STO-251.

## Per finding

| Finding | Reproduced | Test (new or changed) | Fix | Files |
|---|---|---|---|---|
| R1-F1, R1-F3, R1-F12 (STO-197, STO-198, STO-195, STO-196) | yes: before the fix every new fence test failed (no `lease_generation` row, `set_lease_lost_handler` missing, a stale claim, checkpoint, finish, requeue and content write all changed rows) | `test_schema.py::test_base_migration_inserts_the_fence_at_zero__STO_197`; `test_corpus_store.py::test_fence_is_checked_inside_the_write_transaction__STO_197`, `::test_fence_check_before_file_work__STO_197`; `test_jobs.py::test_each_lease_carrying_write_below_the_fence_changes_nothing__STO_197`, `::test_step_6_raises_the_fence_with_recovery__STO_197__STO_166`; `test_originals.py::test_purge_checks_the_fence_before_deleting_files__STO_143__STO_197`, `::test_purge_rows_are_fenced__STO_143__STO_197`; `test_lease.py::test_holder_stalled_inside_a_unit_commits_before_the_successor__STO_195` (case b, two processes), `::test_stale_holder_that_meets_the_fence_frees_the_lock__STO_195__STO_197`, `::test_lost_registry_row_never_reissues_a_generation__STO_196`, `::test_unreadable_corpus_values_write_nothing__STO_190`, `::test_step_6_busy_is_retried_at_each_heartbeat__STO_190`, `::test_step_6_below_the_fence_gives_the_lease_up__STO_195`, `::test_lapsed_holder_renews_before_a_content_write__STO_198`, `::test_wall_clock_jump_renews_before_writing__STO_198`, `::test_a_stale_row_is_not_confirmation__STO_198`; contract `job_queue_contract.py::test_a_stale_generation_writes_nothing__STO_197`. Changed: `test_lease.py` STO-190 (fence 5 before the old claim; fence after each acquire), STO-194 and STO-195 (a) (recovery is part of acquire; units write rows and are checked exactly once), STO-196 (fence 3) | Fence row in the base migration. `SqliteCorpusStore.write(lease=...)`: lease check outside the transaction, then the STO-197 fence query first inside `BEGIN IMMEDIATE` (after the version check); a refusal rolls back, logs at warning with both generations (STO-289), calls the handler set by `set_lease_lost_handler`, raises `LeaseLost`. `fence_check(lease)` for work outside the database. Claim, checkpoint, finish, requeue are lease-carrying writes. `requeue_orphaned` is the step 6 transaction: insert a missing row at the highest job generation, raise to `g` or raise `LeaseLost`, then recovery. `WorkerLease`: steps 3 and 5 read fence and highest job generation before the registry transaction (error: lock given back, nothing written); `g = 1 + max(row, fence, jobs)`; step 6 is built into `try_acquire` after the heartbeat starts, `STO_DB_BUSY` retried at each heartbeat interval; the verifier renews a heartbeat older than `lapse_s - heartbeat_s` on the UTC wall clock (`_wall_now`) and never takes a row that old as confirmation; any `LeaseLost` route gives the lease up (lost flag, warning, heartbeat stopped, Release update, `worker.lock` freed once). `purge` runs the lease and fence checks before deleting files and writes rows in a fenced transaction | `storage/corpus.py`, `storage/jobs.py`, `storage/lease.py`, `storage/originals.py`, `storage/migrations/corpus/0001_base.sql`; `tests/support/lease_holder.py` (commands `unit_hold`, `unit_gate`, `finish`, `stop_beat`, `locked?`; units write a `sources` row; `--recover` removed) |
| R1-F4 | yes: the job stayed `running` and the second job never ran (timeout) | `test_worker.py::test_finish_error_is_retried_and_does_not_block_the_corpus__STO_168__STO_161`, `::test_requeue_error_is_retried__STO_165` | A failed `finish` or `requeue` (storage error) is kept as a pending change and retried at the next ticks before anything is claimed; the slot is already released; at release it is tried once more, then the job is requeued. `LeaseLost` drops it | `storage/worker.py` |
| R1-F5, R3-F1 | yes: the job ended `failed` | `test_worker.py::test_disk_full_pauses_the_job_until_resume__STO_288` | `STO_DISK_FULL` from a handler or its checkpoint pauses the job with `pause_reason = 'disk'`; it is not claimed until `resume` | `storage/worker.py`, `storage/jobs.py` |
| R1-F6 | yes: the job came back `queued` with the control set | `test_jobs.py::test_pending_control_applies_on_recovery__STO_166__STO_164`, `::test_pending_control_applies_on_requeue__STO_165__STO_164`, `::test_pause_reason_lifecycle__STO_164`; contract `::test_a_pending_control_applies_when_a_job_returns__STO_164` | Recovery, requeue and the runner's pause apply a pending control in the same transaction: `cancel` cancels with a run report (also at the crash limit), `pause` pauses with the recorded reason (unless the crash limit fails it). A pause request records `pause_reason = 'deferred'` with `control`; resume, a cancel request and any final state clear it | `storage/jobs.py` |
| R1-F7 | yes: the low job was preempted and reclaimed at every unit | `test_jobs.py::test_preemption_only_for_a_job_the_next_claim_could_take__STO_165`; `test_worker.py::test_no_preemption_for_a_job_the_claim_cannot_take__STO_165` (slot held by a `slots_holder` child) | `should_preempt(skip_cpu_heavy, kinds)` uses the claim's filters. `JobContext` passes the handled kinds and the next claim's slot state (a slot this job holds comes back; otherwise `available()`) | `storage/jobs.py`, `storage/worker.py` |
| R1-F8 | yes: the job of an unknown kind ended `failed` | `test_jobs.py::test_claim_takes_only_handled_kinds__STO_161`; `test_worker.py::test_job_of_an_unknown_kind_stays_queued__STO_161` | Claim SQL per STO-161: `(:skip_cpu_heavy = 0 OR cost_class <> 'cpu-heavy') AND kind IN (:handled_kinds)`; an empty list claims nothing; the worker passes its handler kinds | `storage/jobs.py`, `storage/worker.py` |
| R1-F10 | yes: the INSERT committed | `test_corpus_store.py::test_read_on_a_write_store_refuses_writes__STO_051`; contract `corpus_store_contract.py::test_a_read_transaction_never_writes__STO_051` | `read()` on a write store sets `query_only` for the transaction | `storage/corpus.py` |
| R1-F11 | yes: no warning for a slow content write or checkpoint | `test_corpus_store.py::test_only_declared_writes_are_exempt_from_the_bound__STO_051`; `test_jobs.py::test_slow_checkpoint_is_warned_unless_declared__STO_051` | `write(exempt=...)` with `document`, `propagation` or `swap` is the only exemption; `checkpoint` and `JobContext.checkpoint` pass `exempt` through; any other value is `ValueError` | `storage/corpus.py`, `storage/jobs.py`, `storage/worker.py` |
| R3-F3 | test gap: passes on the old code; with `CpuHeavySlots.release` made a no-op (a pytest plugin in a scratch directory, nothing in the repo) it fails with "timed out waiting for two cpu-heavy jobs in a row" | `test_worker.py::test_cpu_heavy_slot_released_after_finish_pause_and_preemption__STO_163` (finish, pause and preemption through `run_worker`) | Test only; the slot order and releases were already right | `tests/storage/test_worker.py` |
| R3-F11 | test gap, confirmed by reading: the old cross-process test stopped A at the registry check; the new test fails on the old code (no fence) | `test_lease.py::test_stale_holder_that_meets_the_fence_frees_the_lock__STO_195__STO_197` (A passes its lease check, is held before `BEGIN IMMEDIATE`, B takes over and releases, A meets the fence, frees `worker.lock`, C acquires at step 3) and the case (b) test above | See the first row | `tests/support/lease_holder.py`, `tests/storage/test_lease.py` |
| R3-F15 | yes: a planted `subprocess.Popen([sys.executable, "-m", "retrellysrag.storage.worker"])` was not flagged | `test_worker.py::test_scan_flags_what_mst_020_forbids__MST_020`, `::test_no_daemon_or_detached_process__MST_020` | The scan flags every process launch (`subprocess.*`, `os.spawn*`, `os.exec*`, `os.system`, `os.posix_spawn*`, `multiprocessing.Process`, `asyncio.create_subprocess_*`), naming a launch of the worker or package; `ALLOWED_LAUNCHES` (empty) lists reviewed exceptions; the test asserts it scanned over 50 files including `storage/worker.py` | `tests/storage/test_worker.py` |

Other test changes caused by the fence: `test_jobs.py` `Env` becomes holder at generation 1
through `requeue_orphaned`, and tests at generation 2 call `hold(2)`; `test_enqueue__STO_160`
installs a lease check before its claim; `test_crash_recovery_requeue_and_loop_limit__STO_166`
expects `LeaseLost` for a second step 6 at the same generation; `test_corpus_store.py`,
`test_originals.py` and `test_slots.py` set the fence for their token;
`job_queue_contract.py` makes each writing test holder through `requeue_orphaned`.

## Deviations and assumptions

1. **`kinds=None` claims any kind.** `claim_next` and `should_preempt` take `kinds` (and
   `skip_cpu_heavy`) as optional keywords; `None` means any kind, for callers that are not a
   handler table (tests, the lease-holder child). The worker always passes its kinds, and `[]`
   claims nothing as STO-161 says.
2. **A purge with no known row checks nothing more.** `purge` refuses a missing or not-held
   lease first, as before. The fence pre-check runs only when there is a file to delete. This
   keeps `tests/storage/test_protocols.py` (not mine), whose `lease_token` fixture never sets
   the fence, passing for the "no row" contract test.
3. **The heartbeat thread also gives the lease up.** The Heartbeat paragraph has the runner
   thread run the Release update and free `worker.lock` before its next write. That happens
   (the verifier, the fence handler and the worker loop all do it), and in addition the
   heartbeat thread does it itself when no acquire or release holds the mutex, so an idle
   holder does not keep `worker.lock` until it writes. Safety rests on the fence either way.
4. **Step 6 losing returns `held_elsewhere`.** When the fence is already at `g` or above,
   `try_acquire` gives the lease up (STO-195) and returns `held_elsewhere`, not an error.
5. **Recovery is no longer a hook.** `try_acquire` runs `requeue_orphaned` itself; the worker's
   hook was removed. A caller that still registers it as an `on_acquire` hook would lose the
   lease (its second raise fails).
6. **Every lease-carrying write needs the verifier.** With none installed, a claim, finish or
   requeue is refused like a content write. Tests that drive the queue without a
   `WorkerLease` install an accepting verifier.
7. **The verifier's registry re-read stays** (every 0.5 s at most), now with the STO-198 rule
   that a row whose heartbeat is older than the margin is renewed, not trusted.
8. **A runner pause with a cancel pending cancels.** `finish(..., "paused")` on a job whose
   `control` is `cancel` writes `cancelled` with its report ("a cancel wins").
9. **Recovery counts every recovered job.** `crash_resumes` + 1 also for a job cancelled at
   recovery. A disk pause sets no `error_code`.
10. **No bound on retries.** A pending job change is retried at every tick, and a busy step 6
    at every heartbeat interval, until written or the lease is lost (the spec gives no bound).

## Spec points not met, and follow-ups

- `src/retrellysrag/storage/protocols.py` (not in this unit's files) still declares the old
  signatures: `JobQueue.claim_next` without `kinds`, `should_preempt` without
  `skip_cpu_heavy`/`kinds`, `checkpoint` without `exempt`, `CorpusStore.write` without
  `exempt`, and no `CorpusStore.fence_check`. The implementations accept the old calls, so
  `isinstance` checks pass, but code written against the Protocols cannot pass the new
  arguments.
- The plan's requirement map needs rows for STO-197 and STO-198 (left to the coordinator).
- STO-198 and STO-143 narrow, but do not close, the window for file writes by a holder that has
  just lost the lease (open point 14); `test_purge_rows_are_fenced__STO_143__STO_197` shows the
  documented outcome (file gone, rows kept).
- Nothing here ran on Windows or Linux.

## Commands and results

| Command | Result |
|---|---|
| `uv run pytest -q tests/storage tests/platform` | exit 0: 363 passed, 1 deselected, 160.6 s (macOS) |
| `uv run ruff check` | exit 0 |
| `uv run ruff format --check` | exit 0, 192 files already formatted |
| `uv run pytest -q tests/config/test_takes_effect.py` (drives `run_worker`) | 3 passed |

The new tests over about 10 s are marked `slow` with a timeout (case (b) of STO-195, the R1-F7
and R3-F3 worker tests). Every wait is bounded. Child processes are stopped with
`tests/support/procs.py` `stop()`, `suspend_tree()` and `resume_tree()`.
