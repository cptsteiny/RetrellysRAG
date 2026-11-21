# M0 Task 18: Machine-wide limit on `cpu-heavy` jobs

Status: tests pass on macOS (uv-managed Python 3.13). Not committed. Windows, Linux and
Python 3.12 were not run here.

## Files

Created: `src/retrellysrag/storage/slots.py`, `tests/storage/test_slots.py`,
`tests/support/slots_holder.py` (child process that holds slots), this report.
Changed (minimal): `src/retrellysrag/storage/jobs.py`.

## Change to `jobs.py`

- `JobRecord` gains a last field `notices: tuple[Notice, ...] = ()` (default, so no caller breaks).
- New `SlotProbe` Protocol (`available() -> bool`), exported.
- `SqliteJobQueue.__init__(store, cfg, *, slots: SlotProbe | None = None)`.
- `get` adds `STO_CPU_HEAVY_WAIT` (corpus = `corpus_id`) when `slots` is given, the job is `queued`,
  `cost_class == 'cpu-heavy'` and `slots.available()` is false. `list`, `enqueue` and `claim_next`
  are unchanged and never carry the notice. `STO_CPU_HEAVY_WAIT` already existed in `storage/codes.py`.

## Requirement IDs covered by passing tests

STO-163: `try_take` None while another process holds the slot and free after it ends or is
killed; slot files `locks/cpu-heavy-<n>.lock`, count from `data.worker.max_cpu_heavy_jobs`
(default 1); two objects in one process share the limit; `available()` keeps nothing; slots are
per data home, not per corpus; `get` carries `STO_CPU_HEAVY_WAIT` only for a queued `cpu-heavy`
job while no slot is free, and not for other classes, running jobs, or a queue built without
slots. The two-process test `test_cpu_heavy_limit_across_corpora__STO_163` is written and is
`xfail(strict=True, reason="Task 19")`; it fails now because `tests/support/worker_entry.py` does
not exist ("a worker process ended early").

## What Task 19 must do

- In the worker, build one `CpuHeavySlots(data_home, cfg)` per process and pass it to every
  `SqliteJobQueue(store, cfg, slots=slots)`.
- Before claiming: `slot = slots.try_take()`. If `slot is None`, call
  `queue.claim_next(token, skip_cpu_heavy=True)`. If a slot was taken, call `claim_next(token)`;
  if the claimed job is not `cpu-heavy` (or nothing was claimed), `slots.release(slot)` at once.
  Keep the slot while the claimed `cpu-heavy` job is `running`; `release(slot)` when it leaves
  `running` (finish, pause, preemption, lease loss). The OS frees it if the process dies.
- Provide `tests/support/worker_entry.py` accepting `--data-home D --corpus ID --idle-exit
  S|never` and the job kind `count_units` (`units`, `sleep_s`) in `tests/support/job_kinds.py`, then
  remove the xfail mark from `test_cpu_heavy_limit_across_corpora__STO_163` in
  `tests/storage/test_slots.py`. That test passes `--corpus` the corpus id (`rec.corpus_id`); change
  it if the entry takes the uid. The test sets heartbeat 1, lapse 3, election poll 2 and expects the
  waiting job to start within `election_poll_s + 2 s` after the running process is killed.
- Note: `available()` and `try_take()` use a transient OS lock; a probe from `get` can make a
  concurrent `try_take` of another process miss for microseconds. The worker tries again at its
  next tick, so this only costs one tick.

## Commands run

- `uv run pytest -q tests/storage/test_slots.py tests/storage/test_jobs.py`: 35 passed, 1 xfailed
  (exit 0).
- `uv run ruff check` and `uv run ruff format --check` on the four code files: exit 0 (see the
  summary). The whole-repo ruff run currently reports problems only in Task 21's in-flight
  `tests/api/` files, not mine.
- `uv run pytest -q --ignore=tests/api --ignore=tests/plugin`: 526 passed, 2 xfailed (the other
  xfail is Task 9's). `tests/api` did not collect while Task 21 was in progress.
