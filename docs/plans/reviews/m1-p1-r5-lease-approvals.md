# M1 P1 review R5: Lease and approvals (Tasks 8 and 12)

Reviewer: `code-reviewer` (adversarial). Plan: `docs/plans/2026-11-29-m1-p1-storage-core.md`,
Tasks 8 (commit `0ae1020`) and 12 (commit `5c2f7ab`), review unit R5. Reports:
`docs/plans/reports/m1-p1-task-08.md`, `docs/plans/reports/m1-p1-task-12.md`.

Standard: spec 02 (section 3, STO-032, STO-034; section 12 Acquire, Heartbeat, Release,
STO-195 to STO-198; STO-111; STO-342, STO-343; section 14 registry row; section 18 notes),
the decision log (D-058), spec 13 OPS-083, OPS-084, OPS-089, and the plan's choice 2,
"Error boundaries" and Task 8/12 text.

Probes ran in a scratch worktree at `fffed32` (`git worktree add --detach`), under
`tests/_review_r5/`, on Python 3.13, macOS. Mutants were applied only inside that worktree.
The worktree was removed afterwards; nothing in the shared tree was changed except this file.

## Summary

| Class | Count | IDs |
|---|---|---|
| must-fix | 0 | |
| should-fix | 4 | R5-F1, R5-F2, R5-F3, R5-F4 |
| note | 4 | R5-F5, R5-F6, R5-F7, R5-F8 |

No blocker. F1 and F2 are confirmed by probes and are small fixes in `lease.py`; F1 is latent
until Task 21 registers the first real `on_os_lock` hook, and F6 is a constraint Task 18 must
honour.

## Findings

### R5-F1: `LeaseLost` from an `on_os_lock` hook at a step-3 acquire ends the worker loop

| Field | Content |
|---|---|
| ID | R5-F1 |
| Class / severity | should-fix (major; fix before Task 21 registers `vector_file_checks`, cheapest now) |
| Status | confirmed (probe) |
| Requirement | STO-195 ("`LeaseLost` is an internal exception of storage ... A holder that finds `LeaseLost` by any route ... rolls back, stops its heartbeat, runs the Release registry update, releases `worker.lock`, logs at warning and starts no new unit"); section 12 step 6 (a `LeaseLost` there means "this process has lost the lease"); plan Task 8 deviation 1 |
| Where | `src/retrellysrag/storage/lease.py:490-493` (`except LeaseLost: raise`); `src/retrellysrag/storage/worker.py:480` (`self._acquire` is outside `_step`'s `try ... except LeaseLost`), `worker.py:671` (`run` catches only `RagError`) |
| Scenario | A holder takes `worker.lock` at step 3; at step 6 its `on_os_lock` hook (Task 21's `vector_file_checks`) makes a fenced write and meets a successor's fence (or the verifier refuses after a stall). `_run_os_lock_hooks` gives the lease up and re-raises; `try_acquire` re-raises; the worker's `_step` does not catch it; `run()` catches only `RagError`, so `run_worker` raises `LeaseLost` and the worker thread ends. Every other corpus that worker served is abandoned until restart. The same leak exists for an `on_acquire` hook (M0), and the MCP server's acquire at enqueue (STO-191) would see an internal exception. |
| Evidence | Probe `test_probe_worker_survives_leaselost_from_os_lock_hook`: `WorkerLease.__init__` wrapped to append an `on_os_lock` hook raising `LeaseLost`; a queued job; `run_worker` on a thread. Result on `fffed32`: `AssertionError: LeaseLost('fenced during vector_file_checks')`: the loop ended with the exception within 3 s. Step 6's own `LeaseLost` (`_become_holder`) already returns `held_elsewhere` (`lease.py:460-462`), so the two routes disagree. |
| Suggested fix | In `try_acquire`, after the give-up, turn a `LeaseLost` from `on_os_lock` (and from `on_acquire`) into `AcquireResult("held_elsewhere", None)`, as step 6 does; keep `STO_DB_CORRUPT` raised. Add the probe as a test. Do not leave it to Task 21's worker change alone, since a server-side acquire also calls `try_acquire`. |

### R5-F2: an `OSError` from the heartbeat-time lock try kills the heartbeat thread

| Field | Content |
|---|---|
| ID | R5-F2 |
| Class / severity | should-fix (major) |
| Status | confirmed (probe) |
| Requirement | STO-111 ("Its heartbeat thread tries `worker.lock` without waiting at each heartbeat ... it keeps its interval throughout"); section 12 Heartbeat ("A busy registry is retried within the interval"); plan Task 8 error boundary ("Heartbeat-time lock try: lock not free, retry at the next heartbeat"); STO-235 (the open-file limit that makes `EMFILE` a real outcome) |
| Where | `lease.py:708-711` (`_take_lock_late` is called outside the loop's `try`), `lease.py:732` (`lock.try_acquire()`), `lease.py:880` (`held.lock.release()` inside `_free_lock`, which re-raises when the lock is still held) |
| Scenario | A step-5 holder (no `worker.lock`) runs its heartbeat. At one beat `OsLock.try_acquire` raises `OSError` (`EMFILE` under a low open-file limit; filelock re-raises any open or `flock` error that is not contention). The exception leaves `_heartbeat_loop`; the thread ends without setting `lost`. The row's `heartbeat_at` stops; after `lapse_s` another process takes the lease by step 3 or 5, and this process learns of it only at its next write's verifier. Until then it never takes `worker.lock` again (no vector-file writes for the rest of the hold), and an idle holder silently lapses. M0's loop caught errors of `_beat` only; `_take_lock_late` is new code without that cover. |
| Evidence | Probe `test_probe_heartbeat_survives_lock_try_oserror`: a step-5 hold (another process holds the lock, the released row aged by SQL), the shared `OsLock.try_acquire` patched to raise `OSError(EMFILE)`. Result: `AssertionError: heartbeat thread died` (`stopped daemon`, `lost=False`). |
| Suggested fix | Wrap the `_take_lock_late` call in the loop with the same `except (RagError, sqlite3.Error, OSError)` as `_beat`: log at warning, make sure a lock just taken is freed (through `_free_lock`) and `has_lock` is false, and retry at the next beat. Add the probe as a test. |

### R5-F3: STO-342's "still that old" re-check in step 5 is not tested

| Field | Content |
|---|---|
| ID | R5-F3 |
| Class / severity | should-fix (major: a requirement clause whose tests pass with it broken) |
| Status | confirmed (mutant + probe) |
| Requirement | STO-342 ("... proceeds as step 5, whose transaction re-checks that the row is still released and still that old"); section 12 step 5 |
| Where | `lease.py:665` (`if row is None or not self._takeable(row)`); tests `tests/storage/test_lease_released_at.py::test_step_5_rechecks_a_released_row__STO_342` (its seam makes D take the row, so only the holder-heartbeat branch is re-checked) and `::test_released_row_newer_than_lapse_is_not_taken__STO_342` (refreshes `released_at` before each call, so step 4 refuses and step 5 is never reached) |
| Scenario | Mutant: step 5's in-transaction test is M0's `self._lapsed(row.heartbeat_at)` instead of `_takeable(row)`. A released row has `heartbeat_at` null, which `_age` reads as infinitely old, so step 5 takes any released row whatever its `released_at`. Interleaving: C's step 4 sees a released row older than `lapse_s`; before C's step-5 transaction another process takes the lease and releases it again (fresh `released_at`); C must return `held_elsewhere`, but the mutant takes over. |
| Evidence | With the mutant in the scratch worktree, `pytest tests/storage/test_lease_released_at.py tests/storage/test_lease_os_lock_retry.py -k STO_342`: 9 passed (all of them). Probe `test_probe_step5_rechecks_released_at_age` (C's `_corpus_values` seam re-releases the row with a fresh `released_at` and a higher generation): passes on `fffed32`, fails on the mutant. |
| Suggested fix | Add the probe's case to `test_lease_released_at.py` (seam re-releases the row between step 4 and step 5; assert `held_elsewhere` and the row unchanged). |

### R5-F4: a loss found by another thread just after the flag write is confirmed leaves `worker.lock` held

| Field | Content |
|---|---|
| ID | R5-F4 |
| Class / severity | should-fix (minor: narrow window, liveness only) |
| Status | confirmed (probe) |
| Requirement | STO-195 (the holder "releases `worker.lock`"); section 12 Heartbeat ("The heartbeat thread may also give the lost lease up itself ... when no acquire or release of the same `WorkerLease` is in progress, so an idle holder does not keep `worker.lock`"); report window 4 |
| Where | `lease.py:753-769` (after `confirmed` is computed the heartbeat thread still holds the mutex until `finally`), `lease.py:710-711` (`if held.lost: return` exits without a drop), `lease.py:800` (`_mark_lost` of the other thread cannot take the mutex) |
| Scenario | The heartbeat takes the lock, the flag write commits, `confirmed` is true. Before the heartbeat thread releases the mutex, a writer thread's verifier (or the fence handler) calls `_mark_lost`: `lost` is set (so `os_lock_held` is false at once, which is safe), but its non-blocking mutex try fails, so it does not drop. The heartbeat thread then returns, sees `lost`, and ends. Nobody holds an acquire or release, yet `worker.lock` stays held until some later call on this lease (a worker tick, a write, an acquire). In a process with no further activity on that corpus, the successor never gets `worker.lock`, so it writes no vector file and claims no `rebuild_vector_file`. The window before confirmation is handled correctly (see "Checked and sound"). |
| Evidence | Probe `test_probe_lost_after_flag_confirm_keeps_worker_lock`: the `os lock taken` log call (inside the window) starts a thread that calls `_mark_lost` and joins it. Result: the heartbeat thread ends, `os_lock_held` is false, and `timed out after 10 s waiting for worker.lock freed`. |
| Suggested fix | When the heartbeat loop leaves because `held.lost` (after `_take_lock_late` and after a failed beat), call `self._mark_lost(held)` once more after the mutex is released, so the non-blocking drop is retried by the thread that just freed the mutex. |

### R5-F5: `decide` at exactly the expiry instant is not tested

| Field | Content |
|---|---|
| ID | R5-F5 |
| Class / severity | note (minor test gap; the code is right) |
| Status | confirmed (mutant) |
| Requirement | STO-032, OPS-084 ("a request past its `expires_at`"; "Approving an expired request returns `OPS_APPROVAL_EXPIRED`"); plan Task 12 (`decide`'s `requested_at >= :cutoff`) |
| Where | `src/retrellysrag/storage/approvals.py:159`; `tests/storage/test_approvals.py::test_expired_request_cannot_be_approved__STO_032` (decides only at `ttl + 1 ms`) |
| Scenario | Mutant `requested_at > ?`: at exactly `requested_at + ttl_hours`, `effective_state` says `pending` while `decide` refuses it, so `retrellys approve` would show a pending request it then reports as expired. |
| Evidence | With the mutant, `tests/storage/test_approvals.py`: 10 passed. |
| Suggested fix | Add `decide(now=requested_at + ttl)` is True to the expiry test (a second request, so the first stays for `expire`). |

### R5-F6: `before_lock_release` hooks run synchronously on a writer thread that finds the loss (Task 18 constraint)

| Field | Content |
|---|---|
| ID | R5-F6 |
| Class / severity | note (for Task 18; unverified as a deadlock until Task 18 exists) |
| Status | unverified (the call path is confirmed by reading; whether it deadlocks depends on Task 18's lock) |
| Requirement | STO-111, STO-343, SR-23 (every free enters the hooks); plan Task 8 deviation 11 |
| Where | `src/retrellysrag/storage/corpus.py:483-485` and `:496-497` (`_tell_lost` on a fence refusal) and the verifier (`lease.py:917-919`, `:935`, `:960`) both reach `_mark_lost`, which, when the mutex is free, runs `_drop` then `_free_lock` and enters every `before_lock_release` hook on the calling thread |
| Scenario | Task 18's hook takes the per-corpus file-write lock. If a writer thread ever holds that lock while it makes a lease-carrying write or calls the verifier (for example a rebuild that holds it across the rename and its step-5 transaction, or a write guard that renews under the lock), a refusal on that thread runs the hook, which waits for the lock the same thread holds: self-deadlock with a non-reentrant lock. Deviation 11 names only `release()`. |
| Evidence | Reading the call chain; no Task 18 code yet. |
| Suggested fix | Say it in the `before_lock_release` docstring and in Task 18's brief: a hook may run on any thread that finds the loss, so the write-lock hook must be reentrant for its owning thread (or Task 18 makes no lease-carrying write or verifier call while holding it). R8 should check it. |

### R5-F7: STO-342 turns an ordinary step-2 race into a lock-less takeover

| Field | Content |
|---|---|
| ID | R5-F7 |
| Class / severity | note (spec point for the coordinator; the code follows STO-342 as written and stays safe) |
| Status | confirmed (exact reasoning) |
| Requirement | STO-342; section 12 step 4 ("its `holder_id` is null (a process that just took the lock has not yet written the row) ... return `held_elsewhere`") |
| Where | `lease.py:647-655` (`_takeable`), `lease.py:579-584` |
| Scenario | Any corpus whose last holder released cleanly more than `lapse_s` ago (every idle corpus) has a released, old row. D wins step 2 and is in step 3 reading the corpus values (which may run choice 4's read-path migration, backup included). C loses step 2, sees the old released row at step 4, and takes the lease by step 5 without the lock. D's step-3 transaction then finds C fresh with `holds_os_lock = 0` and backs off. Both decisions are inside `BEGIN IMMEDIATE` on a re-read row, so no generation repeats and the fence decides writes; the cost is one heartbeat of no vector-file writes, `rebuild_vector_file` left unclaimed meanwhile, and an info line saying "lease taken over" with `old_generation` for what was a free corpus. Step 4's stated reason for refusing a null holder no longer holds once `released_at` is old. |
| Evidence | Reading `_take`, `_take_with_lock`, `_take_lapsed`; step 3 reads `_corpus_values` before its registry transaction (`lease.py:632`). |
| Suggested fix | None needed for P1. If the coordinator wants it narrowed, a spec change could let step 4 treat a released row as takeable only after it has also seen the lock held across two polls, or log the released-row path as "acquired" rather than "taken over". |

### R5-F8: deviations judged acceptable that later tasks must honour

| Field | Content |
|---|---|
| ID | R5-F8 |
| Class / severity | note |
| Status | confirmed (reading) |
| Requirement | plan Task 8 Interfaces (`run_due_os_lock_hooks`; "Task 18's write guard calls it before its first vector-file write") |
| Where | `lease.py:508-509` (`hooks_guard`), `lease.py:301-318` |
| Scenario | A `run_due_os_lock_hooks` call made from inside an `on_os_lock` hook (Task 21's `vector_file_checks` going through Task 18's write guard) does not run the list and returns `file_writes_allowed`, which is False until the list has returned. If Task 18's guard refuses on False, `vector_file_checks` can never write its tombstones, sweeps or delta append, and `file_writes_allowed` never becomes true. |
| Evidence | Reading; the report states it (deviation 2). |
| Suggested fix | Task 18's brief: writes made by `vector_file_checks` check `os_lock_held` under the write lock, not `file_writes_allowed` or the guard's `run_due_os_lock_hooks` call. |

## Implementer deviations, judged

| Task | # | Deviation | Verdict |
|---|---|---|---|
| 8 | 1 | `LeaseLost` from an `on_os_lock` hook at step 3 raised out of `try_acquire` | Not acceptable as is: R5-F1 |
| 8 | 2 | Nested or concurrent `run_due_os_lock_hooks` returns False | Acceptable; constraint for Task 18 (R5-F8) |
| 8 | 3 | Refusals inside steps 2 and 3 free the lock directly | Acceptable: no hold or token exists, step 1 first drops any hold of the same corpus, and one `WorkerLease` per process means the shared `OsLock` has no other hold for that corpus |
| 8 | 4 | `_Held` fields (`lock_confirmed`, `released`, `hooks_guard`) | Acceptable; `lock_confirmed` is what keeps `os_lock_held` false between the take and the commit |
| 8 | 5 | `status` refused on an older registry | Conforms to spec 02 section 14, registry row ("every operation of the repository is refused with `STO_SCHEMA_TOO_NEW`") |
| 8 | 6 | Extra tests (flag-write failures, `STO_DB_CORRUPT`, SR-11) | Good |
| 8 | 7 | Test (2) releases on a helper thread | Acceptable, same path |
| 8 | 8 | Order observed through the hook | Acceptable; note `_free_lock` clears `lock_confirmed` itself, so the "mark" is guaranteed even on a path whose caller forgot to mark |
| 8 | 9 | `os_lock_held` reads memory only | Acceptable if Task 18's guard renews through the verifier first (plan Task 18); R8 to check |
| 8 | 10 | Log wording | Acceptable |
| 8 | 11 | `release` waits for a heartbeat give-up blocked in a hook | Acceptable; widen the warning to every loss route (R5-F6) |
| 12 | 1 | `decided_at` of `decide`/`expire` is the caller's `now` | Acceptable: the judged and recorded instant are one value; `now` is validated to the exact UTC text form |
| 12 | 2 | `finish` overwrites `decided_at`/`decided_by` | As the plan says; the approval instant survives only in P3's audit events (OPS-086). Acceptable |
| 12 | 3 | Module docstring of `registry.py` also changed | Docstring only; acceptable |
| 12 | 4 | Argument checks raising `ValueError` | Acceptable; checked before any write and tested |
| 12 | 5 | Malformed stored `requested_at` compared as text | Acceptable: only `record_pending_approval` writes it, with `utc_now()` |
| 12 | 6 | `expire`'s `by` from the caller | Acceptable |

## Checked and found sound

- Release writes `released_at` in the same `UPDATE` and `WHERE` as M0; a release matching no
  row writes nothing (`lease.py:806-820`), and its test proves the second clause.
- Steps 4 and 5 use one predicate; step 5 re-reads the row inside `BEGIN IMMEDIATE` and
  computes the generation from the re-read row, so two racing takeovers (or a step-3 and a
  step-5 racer) never issue one generation twice. Step 3 does not clear `released_at`.
- A null `released_at` is never old (`_takeable`); mutant m1 of the report is caught.
- SR-8: the flag write is conditional on corpus, holder and generation
  (`lease.py:771-779`); zero rows gives the lease up and frees the lock through the hooks;
  mutant m2 caught.
- The window the implementer did not test, a loss found **during** the flag write: probe
  `test_probe_lost_during_flag_write_frees_lock` (another thread runs `_mark_lost` right after
  the write commits): `os_lock_held` never turns true, the due flag is never set, and the lock
  is freed through `before_lock_release` in the order enter (marked, still locked), exit
  (freed). Passed on `fffed32`. Only the post-confirmation window fails (R5-F4).
- Flag-write failure (`STO_DB_BUSY`, `STO_REGISTRY_READONLY`, `sqlite3.Error`) frees the lock
  through `_free_lock`, keeps the lease, retries next beat; the registry row and the lock
  agree (row 0 while freed).
- RR-4: the heartbeat thread only sets the flag; hooks run on the runner thread; a failing
  hook keeps the lease and the flag; `STO_DB_CORRUPT` propagates; mutants m4 and m6 caught.
- `_free_lock` order (clear confirmation, enter hooks, free, exit in reverse); a hook raising
  on entry or exit is logged and the lock still freed; `_holds_lock` is never held while a
  hook runs, so a writer's `os_lock_held` re-check cannot deadlock with a free. Paths through
  it: `release`, `_drop` (heartbeat, verifier, fence handler, step 1), the step-6 and
  `on_acquire` give-backs, the `STO_DB_CORRUPT` give-back at step 3, the worker's `_halt`
  through `release`, the failed flag write.
- The heartbeat take never interleaves with this lease's `try_acquire` or `release` (mutex
  taken without waiting; `try_acquire` holds it through step 6 and the hooks); the heartbeat
  never waits for the mutex. `lock.held` is checked before the take (R-30), within the
  documented one-`WorkerLease` rule.
- `os_lock_held`, `os_lock_checks_due`, `file_writes_allowed` give False for another holder,
  an older generation, another corpus and a lost or released hold.
- SR-11: `try_acquire`, `release`, `request_yield`, `status` and every approvals function call
  `require_version` before any read or write.
- STO-032: each change is one `UPDATE ... WHERE approval_id = ? AND state = ?` inside the
  registry's `BEGIN IMMEDIATE` (`_require_writable` first, so a read-only registry raises
  `STO_REGISTRY_READONLY` before any write, STO-034); the two-process race test fails with the
  state compare removed (report's mutation, consistent with the code). Expiry: `effective_state`,
  `decide` and `expire` use one cutoff and one boundary (pending at exactly `ttl`); the stored
  state is never changed by a read; `now` and `ttl_hours` are required. D-058 and OPS-089 job
  effects are P3's and are not touched here.
- Tests: timing assertions use `wait_for` with margins of seconds; bare sleeps are only poll
  intervals; every child tree is resumed and stopped in a fixture `finally`; the
  `data_home` fixture (space, non-ASCII) is used; no platform skip in these files (the
  approvals read-only test skips only when running as root on POSIX, and none of these files is
  under `tests/cli`, `tests/api/conformance` or `tests/support`).

## Probe record

| Probe (`tests/_review_r5/test_probes.py`, scratch worktree, removed) | On `fffed32` | Meaning |
|---|---|---|
| `test_probe_worker_survives_leaselost_from_os_lock_hook` | failed: `LeaseLost` ended `run_worker` | R5-F1 |
| `test_probe_heartbeat_survives_lock_try_oserror` | failed: heartbeat thread died | R5-F2 |
| `test_probe_step5_rechecks_released_at_age` | passed; failed on the step-5 mutant, which all 9 STO-342 tests pass | R5-F3 |
| `test_probe_lost_after_flag_confirm_keeps_worker_lock` | failed: lock still held 10 s after the heartbeat ended | R5-F4 |
| `test_probe_lost_during_flag_write_frees_lock` | passed | sound |
| `decide` boundary mutant (`>` for `>=`) against `test_approvals.py` | 10 passed | R5-F5 |

## Audit (coordinator, 2026-12-01)

| Finding | Outcome |
|---|---|
| R5-F1 | Confirmed (probe). Task 8 deviation 1 rejected. Fix now in fix batch FB-6: after the give-up, `try_acquire` returns `held_elsewhere` |
| R5-F2 | Confirmed (probe). Fix now in FB-6: the late lock take runs under the heartbeat loop's error handling |
| R5-F3 | Confirmed (mutant). Fix now in FB-6: the reviewer's probe becomes a test |
| R5-F4 | Confirmed (probe). Fix now in FB-6: the lock is freed promptly when the loss is found just after the flag write |
| R5-F5 | Agreed. Test added in FB-6 |
| R5-F6 | Put in Task 18's brief: `before_lock_release` hooks may run on a writer thread that finds the loss, so the file-write lock must not deadlock there (reentrant, or the hook never waits on a lock its own thread holds); R8 checks it |
| R5-F7 | Spec point; end-of-phase spec clarification of STO-342 (a clean release older than `lapse_s` turns a step-2 race into a takeover without the lock; safe) |
| R5-F8 | Put in Task 18's brief: `vector_file_checks` tests `os_lock_held`, not `file_writes_allowed` |

## Re-review of FB-6 (commit 92edc67, 2026-12-02)

Reviewer: `code-reviewer`. Scope: R5-F1 to R5-F5 and the deviations of
`docs/plans/reports/m1-p1-fb-6.md` (`src/retrellysrag/storage/lease.py`). Red runs: scratch
worktree at `f975009` (92edc67's parent) with only the three test files of 92edc67 copied in.
Mutations and probes: scratch worktree at `92edc67`. macOS, Python 3.13. All worktrees removed.

**Verdict: no must-fix, no should-fix.** One note on a window that the F4 fix still leaves
open.

### Per finding

| Finding | Outcome |
|---|---|
| R5-F1 | Resolved. On the parent commit, both cases of `test_lease_lost_from_an_acquire_hook_keeps_the_worker_running` fail, and so does case (c) of `test_file_write_functions_follow_the_hook_outcome`. Mutation M1 (the `on_acquire` `except LeaseLost` removed) fails `[on_acquire]` and case (c). M2 (the step-3 `on_os_lock` branch back to `raise`) fails `[on_os_lock]` and case (c). `_mark_lost` runs on the thread that holds the RLock, so its non-blocking acquire succeeds re-entrantly and `_drop` runs at once. The heartbeat is stopped and not joined. Its later `_beat` matches no row or finds the hold dropped, and its `_take_lock_late` cannot take the mutex while `try_acquire` holds it. `STO_DB_CORRUPT` is still given back and raised |
| R5-F2 | Resolved. M3 (the new `except` in `_take_lock_late` removed) fails `test_lock_error_after_the_take_frees_the_lock_and_retries`: with `has_lock` left true, the loop never calls `_take_lock_late` again. M4 (the loop's `except` narrowed) fails both F2 tests. Both fail on the parent |
| R5-F3 | Resolved. With step 5's in-transaction test mutated to `self._lapsed(row.heartbeat_at)`, `test_step_5_rechecks_the_released_at_age__STO_342` fails (`acquired` instead of `held_elsewhere`) and the other six tests in the file pass |
| R5-F4 | Resolved for the window found. M5 (the `finally` re-check disabled) fails `test_loss_found_just_after_the_flag_write_still_frees_the_lock`, which also fails on the parent. See FB6-N1 for the window that remains |
| R5-F5 | Resolved. The report shows the test failing on the `>` mutant of `decide` |

### FB6-N1: a loss found while another corpus's acquire or release holds the lease mutex keeps `worker.lock` held until that corpus is touched again

| Field | Content |
|---|---|
| ID | FB6-N1 |
| Class | note (severity minor; spec-conformant; liveness only) |
| Status | confirmed (probe) |
| Requirement | STO-195; spec 02 section 12 Heartbeat ("may also give the lost lease up itself ... when no acquire or release of the same `WorkerLease` is in progress, so an idle holder does not keep `worker.lock`"); report deviation 3 ("fixed at every exit of the heartbeat loop") |
| Where | `src/retrellysrag/storage/lease.py:701-719` (`_heartbeat_loop`'s `finally`, one non-blocking try); `:852` (`_mark_lost`); `_mutex` is one per `WorkerLease`, shared by every corpus (`:374`) |
| Scenario | A process holds corpus alpha with `worker.lock` and is idle on it. Its `try_acquire(beta)` is in progress, holding the mutex (in an `on_acquire` hook such as `collect_tmp` or the first checkpoint, in `_become_holder`'s `STO_DB_BUSY` retries, or in `_corpus_values`' read-path migration), or a `release(beta)` is joining beta's heartbeat. Meanwhile a successor takes alpha. Alpha's heartbeat finds the loss, its `_mark_lost` cannot take the mutex, and the `finally` re-check fails for the same reason. The thread then ends. Once beta's acquire returns, nothing retries the give-up. Alpha's `worker.lock` stays held, and the successor (a step-5 holder) writes no vector file and claims no `rebuild_vector_file` until this process touches alpha again. The worker's loop does that at its next tick (`worker.py` `_step`: `lease.lost(token)`, then `_lost`, then `release`), so a `worker` holder frees it quickly. A `server` holder (STO-191's acquire at enqueue) has no such tick |
| Evidence | Probe `test_probe_lost_while_other_acquire_holds_mutex` (in `tests/_review_fb6/`, importing the `env` fixture). `c` acquires alpha at step 3, and `c.try_acquire(beta)` blocks in an `on_acquire` hook. The row of alpha is moved to a successor, and alpha's heartbeat thread ends with `c.lost(token)` true. The hook is then released and beta is acquired. After 4 heartbeats of idleness, alpha's `worker.lock` was still held and `held.dropped` was false: `AssertionError: worker.lock of the lost alpha lease is still held by the idle process` |
| Suggested fix | None needed for P1 (the spec's "may" covers it). When the server-side holder is built, it either checks `lease.lost(token)` on a timer as the worker does, or `try_acquire` and `release` give up any lost, undropped hold of the same `WorkerLease` just before they let the mutex go. Record which in the server task's brief |

### Deviations judged

| # | Deviation | Verdict |
|---|---|---|
| 1 | `_mark_lost` for `on_acquire` too | Acceptable; it matches STO-195's "by any route" and step 6's own route |
| 2 | A lock just taken whose free fails twice stays held, unconfirmed, until the next release or give-up | Acceptable. It cannot block another holder for longer than this hold lives. While the hold is live, its heartbeat is fresh, so no other process can take the lease, and only the lease holder uses `worker.lock`. Release or loss calls `_free_lock` again (`has_lock` is still true). If that also fails, `OsLock` keeps `is_locked` true (filelock 4.2.10 keeps the descriptor when `LOCK_UN` fails), so this process's next step 2 for the corpus reuses the lock, and process exit frees it. The cost falls on the hold itself: `_take_lock_late` is never called again (`has_lock` true), so it makes no vector-file writes for the rest of the hold. `OsLock.release` raises only while the lock is still held, which needs `flock(LOCK_UN)` or `UnlockFileEx` to fail. That is very rare |
| 3 | The re-check runs at every loop exit | Correct for every exit: stop by release (not lost, a no-op), stop by `_mark_lost`, `not alive`, lost after a take, and an uncaught exception. The window across corpora remains (FB6-N1) |
| 4, 5 | The F3 seam in SQL; the F4 seam on `log.info` | Acceptable; a moved log line fails the test loudly |

### Checked and found sound

- **No deadlock with `release()`.** `release()` holds the mutex and joins the heartbeat. The
  heartbeat's `finally` calls `_mark_lost`, which only tries the mutex without waiting, and
  `_take_lock_late` does the same. The heartbeat never waits on the mutex or on `_holds_lock`
  while a hook runs. When the heartbeat does get the mutex in its `finally`, it runs
  `before_lock_release` on its own thread. Before FB-6 it already did that on its
  `not alive` path, so FB-6 adds no new constraint beyond R5-F6, which is in Task 18's
  brief.
- **No double free.** Every `_free_lock` caller holds the mutex (`_drop`, `_release_held`,
  `_take_lock_late`). `_free_lock` reads `has_lock` under `_holds_lock` and clears it only
  after the free succeeds. `_drop` runs once (`dropped`). `_take_lock_late` checks `lock.held`
  first, so it never adopts a lock that another hold of this process owns (R-30). On the
  `changed == 0` and the `not confirmed` paths, a `_free_lock` that raises inside `_drop` is
  caught by the new `except`, which retries the free once while `has_lock` is still true. The
  hold is already dropped, so the `finally` re-check does nothing.
- **`holds_os_lock` and the real lock.** `os_lock_held` needs `lock_confirmed`, which only the
  committed conditional flag write sets, and `_free_lock` clears it before any hook. On every
  FB-6 path where a free fails, the row says 0 and the process may still own the lock. That
  is the safe direction: no writer believes it holds the lock when it does not.
- **Error classes.** `LeaseLost` from acquire hooks gives `held_elsewhere`, retried at the next
  poll. `STO_DB_CORRUPT` gives the lease back and halts. A heartbeat lock error is logged at
  warning and retried at the next beat. A free that fails at the loop's end is logged, and the
  next write or release gives the lease up.
- **The fix-batch tests pass** on `92edc67` (24 selected across both batches, 3.13).
  `wait_for` margins are seconds, every child process is stopped in `env.close`, and none of
  the tests has a skip.

### Audit of the re-review (coordinator)

| Finding | Outcome |
|---|---|
| FB6-N1 | Accepted for P1 (spec "may"; the worker loop gives the lease up at its next tick). The server-side holder task must free `worker.lock` on a found loss without waiting for another corpus: note for its brief (P6). R5 closed (coordinator, 2026-12-02) |
