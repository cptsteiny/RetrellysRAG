# M0 Task 19: Worker loop, crash recovery and multi-process rules

Status: tests pass on macOS (arm64, uv-managed Python 3.13). Not committed. Windows, Linux and
Python 3.12 were not run here.

## Files

Created: `src/retrellysrag/storage/worker.py`, `tests/storage/test_worker.py`,
`tests/storage/test_multiprocess.py`, `tests/support/worker_entry.py`, `tests/support/job_kinds.py`,
`tests/support/mp_child.py` (child for the enqueue, STO-230 and STO-233 tests), this report.
Changed: `tests/config/test_takes_effect.py` (real worker case of CFG-919, xfail removed),
`tests/storage/test_slots.py` (xfail removed; the test killed a process with `kill()` and then
asserted every process alive, so its `poll` now skips the killed one and it kills with `stop`).

## Requirement IDs covered by passing tests

RDM-103, STO-166, MST-092 (kill mid job, resume, one commit per unit); MST-033; STO-191 (idle
exit, two corpora, `corpora=`, yield and the `2 * election_poll_s` quiet time, same run report in
process and in a worker process); STO-164 and STO-165 through the loop (pause, resume, cancel,
preemption at a checkpoint); STO-195 (a resumed stalled holder writes nothing); STO-231 (passive
after each job, TRUNCATE at idle and release, over `wal_truncate_bytes`, a blocked TRUNCATE
retried at the next tick); MST-020 (`ast` scan plus a self-test of the scanner); STO-230 (three
readers, 100 reads each, none over 100 ms while a holder writes); STO-233 (3 writers, 3 readers,
300 rows each, 0 errors; 0.5 s on this machine); STO-163 (`test_cpu_heavy_limit_across_corpora`,
xfail removed, passes); CFG-919 worker case (a `heartbeat_s` written while the loop runs is not
used: the lease keeps beating every second). STO-235 is called by `main`.

## Interface (as in the plan, plus)

- `run_worker(settings, *, kinds, corpora=None, idle_exit_s=300.0, request_yield=False, stop=None)`.
- `JobStopped(reason)`: raised by `JobContext.checkpoint` after it commits the unit when the job
  must stop (`cancel`, `pause`, `stop`, `yield`, `preempt`, `lease_lost`); a handler may raise it.
  The runner then finishes the job `cancelled` or `paused`, or requeues it, or does nothing for a
  lost lease. `JobContext` also has `stop_reason()` and optional `lease_api`, `stop_event` fields.
- `main(argv, *, kinds=None)`: the plan's `main(argv)` plus a keyword for the test entry. With no
  kinds the loop never acquires anything and exits idle. It prints one JSON line.

## Decisions and deviations

1. A lease is kept while the loop idles and released when the loop exits (or on yield). New jobs
   of a held corpus then start at the next tick (0.25 * `election_poll_s`, 0.05 to 1 s).
2. A corpus is competed for only when it has a due `queued` job or a `running` job of a kind the
   table handles; try_acquire at most every `election_poll_s`. A `running` job is included so a
   crashed holder's job is recovered although nothing is `queued`.
3. A claimed job whose kind has no handler is finished `failed` (no error code: no catalog entry
   exists for it); with the empty M0 table nothing is claimed. A handler that raises an unexpected
   exception also fails its job with no code (only the exception class is logged).
4. TRUNCATE sets `busy_timeout = 0` around the pragma (and restores it), so a reader blocks it
   for no time and it is retried next tick. `_wal_checkpoint` uses `store._connection()`
   (module is part of storage; no public method exists).
5. One store (write mode) per active corpus stays open for the life of the loop, opened on the
   loop thread. A data home with many corpora holds that many connections.
6. `on_release` requeues the holder's own `running` jobs (fenced by holder and generation) and
   then truncates. `on_acquire`: requeue_orphaned, `collect_tmp_hook`, a PASSIVE checkpoint.
7. The MST-020 scan allows `daemon=True` only on a `Thread` whose `name` holds "heartbeat" (the
   lease thread). No other `src/` file has a violation.

## Commands and results

- `uv run pytest -q tests/storage tests/config`: 443 passed, 1 deselected, about 130 s, exit 0.
- `uv run pytest -q tests/storage/test_worker.py tests/storage/test_multiprocess.py
  tests/config/test_takes_effect.py tests/storage/test_slots.py`: 30 passed in 68 s, exit 0.
  Slowest: yield test 16 s, stalled holder 12 s, preemption 6 s, competes/yields 6 s.
- `uv run ruff check` and `uv run ruff format --check` on the eight files: exit 0.
- Mutations: no quiet time after a yield, and no `requeue_orphaned` hook, each fail a test.

## Open issues

- Not run on Windows, Linux or Python 3.12. STO-230's 100 ms bound may be tight on a loaded
  2-CPU runner; measured on this machine well under it.
- A worker process stopped by SIGTERM or SIGINT sets the stop event (job requeued, leases
  released); Windows `SIGBREAK` is not handled.
