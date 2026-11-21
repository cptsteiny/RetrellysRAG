# M0 Task 17: Worker lease

Status: tests pass on macOS (uv-managed Python 3.13). Not committed. Windows, Linux and Python 3.12
were not run here.

## Files

Created: `src/retrellysrag/storage/lease.py`, `tests/storage/test_lease.py`,
`tests/support/lease_holder.py` (child process), this report. No existing file was changed.

## Requirements covered by passing tests

| ID | Tests |
|---|---|
| STO-190 | acquire procedure (no row gives `1 + max(jobs.lease_generation)`, a released row gives generation + 1, `held`, `held_elsewhere` from another process); step 6 hooks run, a failing hook gives the lease back; yield request (step 4 and `request_yield`) reaches the holder |
| MST-032 | a killed holder is replaced at once (step 3, `holds_os_lock = 1`); a suspended holder is replaced after `lapse_s` (step 5, `holds_os_lock = 0`) and finds the loss when resumed |
| MST-031 | three reader processes read while the holder writes; `journal_mode` is `wal`; no reader touches the lease row |
| STO-053 | content write refused with no token, a foreign token, a wrong generation, a wrong holder, a released token; allowed for the holder; enqueue, control, registry rows and `nowait_write` need no lease; the verifier re-reads the registry row when its last look is over 0.5 s old |
| STO-193 | three processes, 20 s: every acquisition has its own generation (1..N), no two intervals overlap, the registry row names the process inside its interval, and `worker.lock` is opened only by the lock library (spy on `os.open`, `open`, `io.open`) |
| STO-194 | status gives holder, heartbeat age under 2 s, `STO_NO_WORKER` for no row, a null holder and a lapsed heartbeat; a running job stays `running` after its holder is killed until the next holder recovers it |
| STO-195 | a suspended holder is taken over; after resume its checkpoint and write raise `LeaseLost`, its heartbeat thread ends, and a digest of every table of `corpus.db` equals the one taken after the successor finished the job |
| STO-196 | generations 1, 2, 3 never repeat; stale tokens of generation 1 and 2 change nothing; the row survives every release |
| STO-289 | info lines for acquired, released, taken over (old and new generation), yielded; a warning for a lost lease; no path in any line |

## Interface notes

- `WorkerLease(registry, cfg, *, holder_kind)` as in the plan. `try_acquire`, `release`, `status`,
  `request_yield`, `yield_requested`, `lost`, `on_acquire` as planned. Also `holder_id`,
  `heartbeat_s`, `lapse_s`, `election_poll_s` (read once at construction).
- Constructing a `WorkerLease` calls `set_lease_verifier` with a function that asks every
  `WorkerLease` of the process (weak set), so it is installed again by each new instance.
- The issued token is `jobs.LeaseToken`; `LeaseLost` is `corpus.LeaseLost` (re-exported).

## What Task 19 must call

1. One `WorkerLease(registry, cfg, holder_kind="worker")` per process; `try_acquire(uid)` per corpus
   every `election_poll_s`; `request_yield=True` only when the worker was started with `--yield`.
2. `lease.on_acquire.append(queue.requeue_orphaned)` (and `collect_tmp` from Task 20, the PASSIVE
   checkpoint) before the first `try_acquire`. Hooks run in the thread that calls `try_acquire`, so
   the queue and store must belong to that thread.
3. `lease.on_release.append(...)` for the release steps the spec gives the holder: set its `running`
   jobs `queued` (paused ones stay) and `wal_checkpoint(TRUNCATE)`. `release` calls these hooks
   before the registry update. (Added; the plan lists only `on_acquire`.)
4. At each checkpoint: `lease.yield_requested(token)` (updated at each heartbeat, so up to
   `heartbeat_s` late) then `lease.release(token, yielded=True)`; after a yield do not re-acquire
   for `2 * election_poll_s` (not done here). A normal exit uses `release(token)`.
5. `lease.lost(token)` and `LeaseLost` from `checkpoint` mean: stop, start no new unit; the heartbeat
   has already stopped and the file lock is already given back.
6. The token belongs to the holder thread; the heartbeat thread opens its own registry connections
   and uses no store or queue.

## Deviations and decisions

1. Heartbeat starts before the step 6 hooks, not after. A long hook then cannot let the beat lapse.
2. The verifier does more than the plan says. A content write passes only if the process holds the
   token, the heartbeat has not found the lease lost, and the registry row named this holder and
   generation within the last `min(0.5 s, heartbeat_s)` (it re-reads the row when older). Without
   this, a resumed holder could write content for up to one beat after a takeover (the SQL fence
   covers job rows only). If the registry cannot be read, the token is trusted until `lapse_s`.
3. `release(token, *, yielded=False)` has a keyword the plan lacks, for the "yielded" log line
   (STO-289).
4. One `WorkerLease` per process is a rule, not enforced: two instances in one process would share
   the one `OsLock` of the path and both think they took it.
5. A release that finds the row taken logs the lost-lease warning and changes nothing.
6. After a successor takes over through step 5 and then exits cleanly, the row has no holder while
   the stalled process still holds the OS lock; nobody can acquire until that process dies or its
   heartbeat notices the loss and gives the lock back. This follows the spec (step 4) and is tested
   in STO-196 (the test resumes the old holder first).
7. The test children count opens of `worker.lock` by patching `os.open`, `builtins.open` and
   `io.open` in the child; `filelock` modules are told apart by the caller's module name.

## Commands and results (macOS, Python 3.13)

- `uv run pytest -q`: 516 passed, 1 deselected, 1 xfailed in about 56 s, exit 0.
- `uv run pytest tests/storage/test_lease.py -q`: 12 passed, about 45 s. The slowest test is the
  three-process race (20.6 s, marked `slow`, `timeout(110)`); the others take 1.5 to 4.6 s.
- `uv run ruff check`: all checks passed (exit 0). `uv run ruff format --check`: 117 files already
  formatted (exit 0).
- Mutation check: letting `try_acquire` ignore the OS lock makes the race test fail.

## Open issues

- Not run on Windows or Linux, nor on Python 3.12. The suspend-based tests rely on
  `psutil.Process.suspend` (SIGSTOP or `NtSuspendProcess`); kill-based tests rely on the OS freeing
  the lock when a process ends.
- The test run time (about 45 s) is dominated by real waits for `lapse_s = 3` and the 20 s race.
