# M0 review fixes, storage unit S1, round 2: dead-letter fence, renewal failure, STO-288, MST-020 scan

Fixes for S1-F1 to S1-F4 of `docs/plans/reviews/m0-fix-storage-s1-review.md`, against spec 02
(STO-053, STO-167, STO-191, STO-195, STO-197, STO-198, STO-288, STO-289) and master MST-020.
Every new test was written first and run against the old code, and failed for the reason the
finding states. Nothing is committed.

## Per finding

| Finding | Reproduced (test against the old code) | Tests (new or changed) | Fix | Files |
|---|---|---|---|---|
| S1-F1 (major; STO-053, STO-197, STO-167) | yes: `TypeError`, the methods take no lease, so a stale holder's dead-letter writes cannot be fenced | New: contract `job_queue_contract.py::test_a_stale_holder_records_and_resolves_no_failure__STO_197` (after a successor's step 6, the old holder's `record_failure` on a resolved subject, on a new subject, and its `resolve_subject` each raise `LeaseLost` and add no row; the successor's pass). Changed: `test_jobs.py::test_each_lease_carrying_write_below_the_fence_changes_nothing__STO_197` now also lists "dead letter" (would reopen a resolved row), "new dead letter" and "resolve" (would resolve an open row), each checked against the digest of every table. Callers updated to pass a token: `test_jobs.py` MST-090, STO-167 (two tests), MST-093; contract STO-167 | `record_failure(lease, *, kind, ...)` and `resolve_subject(lease, kind, subject)` take the lease token first (like `checkpoint`/`finish`), check its corpus, and write through `self._store.write(lease=lease, content=True)`: the lease check (with the STO-198 renewal), then the STO-197 fence first inside `BEGIN IMMEDIATE`; a refusal rolls back and raises `LeaseLost`. `content=True` also refuses a `None` lease. `JobQueue` protocol updated to the same signatures (the protocol signature test still passes) | `src/retrellysrag/storage/jobs.py`, `src/retrellysrag/storage/protocols.py`, `tests/storage/contracts/job_queue_contract.py`, `tests/storage/test_jobs.py` |
| S1-F2 (major; STO-198, STO-195) | yes: lease test raised `RagError` (`STO_DB_BUSY`, `STO_REGISTRY_READONLY`) or `sqlite3.OperationalError` instead of `LeaseLost`; worker test saw `STO_DB_BUSY` reach the handler | New: `test_lease.py::test_a_renewal_that_fails_is_a_lost_lease__STO_198__STO_195[busy, readonly, sqlite]` (claim and content write raise `LeaseLost`, corpus digest unchanged, `lost()` true, the registry row released, `worker.lock` free, a "renewal failed" warning). `test_worker.py::test_renewal_on_a_busy_registry_loses_the_lease_not_the_job__STO_198__STO_195` (in-process `run_worker`, two-unit handler; after unit 0 the wall clock jumps 30 s and the worker thread's renewal meets `STO_DB_BUSY`: the handler sees `LeaseLost`, the job is never `failed`, the next acquire recovers it with `crash_resumes = 1` and it ends `succeeded` with each unit once) | `WorkerLease._renew` catches `RagError`, `sqlite3.Error` and `OSError` from the heartbeat update, logs a warning with the code (STO-289), and treats it as "did not match its row": `_mark_lost` (lost flag, heartbeat stopped, Release update, `worker.lock` freed) and returns False, so `write()` raises `LeaseLost`. The worker already maps `LeaseLost` to `_lost` and leaves the job `running` for recovery | `src/retrellysrag/storage/lease.py`, `tests/storage/test_lease.py`, `tests/storage/test_worker.py` |
| S1-F3 (minor; STO-288, STO-289, STO-191) | yes: all three new tests failed (finish retried each tick; no disk pause; yield never reached) | New in `test_worker.py`: `::test_corrupt_database_at_a_job_change_stops_the_corpus__STO_288` (finish raises `STO_DB_CORRUPT`: tried once in 2.5 s, no requeue written, the error lines do not grow after the halt, one "run doctor" line, the lease is released and not taken back, the job stays `running`); `::test_disk_full_at_a_job_change_pauses_the_job_for_disk__STO_288` (a `succeeded` finish meets a full disk: it becomes `paused` with `pause_reason = 'disk'`, no further write over several ticks, and after `resume` the job succeeds with each unit once); `::test_disk_full_pause_backs_off_and_honours_a_yield__STO_288__STO_191` (every finish meets a full disk: three tries in 3.2 s at 0.5 s ticks, the worker logs one line for the job, and a yield request releases the lease) | `_Runner._leave`: `STO_DB_CORRUPT` calls `_halt` (log once at error with "run doctor", drop the pending change, mark the corpus halted, release the lease; `_on_release` writes nothing to a halted corpus; `_step` skips it until the process restarts). `STO_DISK_FULL` on a finish to `succeeded`/`failed` or on a requeue replaces the change with a disk pause and tries it at once; a disk pause (or a cancel or user pause) that still meets a full disk is kept pending and tried again after `election_poll_s`, doubling to at most `DISK_RETRY_MAX_S = 600 s [CAL]`. `STO_DB_BUSY` and other errors are retried at the next tick as before. While a change is pending, the yield check now runs (the release hook tries the change once more). A `STO_DB_CORRUPT` escaping any `_step` also halts the corpus. The "job paused, disk full" warning is now written in `_leave` only (handler path and conversion path) | `src/retrellysrag/storage/worker.py`, `tests/storage/test_worker.py` |
| S1-F4 (minor; MST-020) | yes: the planted-file test found nothing in 16 of the 17 launch files | New: `test_worker.py::test_scan_catches_aliased_and_imported_launches__MST_020`: 17 planted modules written to `tmp_path` and scanned by the same `scan_tree` the `src/` test uses, one per form: `import subprocess as sp; sp.Popen`, `from subprocess import run`, `from subprocess import call as c`, `from subprocess import *`, `os.system`, `import os as o; o.execv`, `from os import execlp`, `os.spawnlp`, `from os import posix_spawn`, `from os import fork`, `asyncio.create_subprocess_exec`, aliased `create_subprocess_shell`, `from asyncio import create_subprocess_exec as cse`, `loop.subprocess_exec`, `multiprocessing.get_context('spawn').Process`, `from multiprocessing import Process as P`, `concurrent.futures.ProcessPoolExecutor`, plus a clean file that must flag nothing. Existing `::test_scan_flags_what_mst_020_forbids__MST_020` unchanged and passing; `::test_no_daemon_or_detached_process__MST_020` now uses `scan_tree` | `_Imports` resolves each module's `Import`/`ImportFrom` aliases; call targets are matched on the resolved dotted name (a call in the chain, `get_context()`, is kept); any `from <launcher module> import <launcher>` and a star import from a launcher module are flagged themselves; `os.exec*`/`os.spawn*` by prefix; `os.fork`/`forkpty`/`setsid` flagged wherever named after resolution; event-loop `subprocess_exec`/`subprocess_shell` by method name; unresolved bare `Popen`/`Process`/`check_output`/`check_call`/`ProcessPoolExecutor` still flagged. Added `getstatusoutput`, `concurrent.futures.ProcessPoolExecutor`, `pty.spawn`/`pty.fork` | `tests/storage/test_worker.py` |

## Deviations and assumptions

1. **S1-F1 signature.** The lease is the first positional parameter of both methods, matching
   `checkpoint`, `finish` and `requeue`. The plan's interface sketch
   (`docs/plans/2026-11-20-m0-foundation.md`, around line 732) still shows the old signatures; I
   left it, because I was told to change the plan only if a mapped test name changed (none did).
   The dead-letter writes also pass `content=True`, so a `None` lease is refused before any SQL.
   Assumption: the M1 work-item sweep (STO-169), which spec 02 lets any process run and which
   moves an item to the dead-letter list at its limit, will write that row inside its own
   unfenced sweep transaction, not through `record_failure`.
2. **S1-F3, disk-full conversion scope.** Only a finish to `succeeded` or `failed`, or a requeue,
   becomes a disk pause. A `cancelled` finish is never turned into a pause (that would undo a
   cancel), and a user pause stays a user pause. Both are retried with the backoff. On `resume`,
   a converted job runs again and skips its committed units. A `succeeded` result whose write met
   the full disk is therefore recomputed, not kept.
3. **S1-F3, backoff.** STO-288 says neither code is retried automatically. A pause that cannot be
   written still leaves the job `running` under a live holder, so it is tried again at
   `election_poll_s`, then twice as long each time, up to 600 s `[CAL]`. That follows the
   reviewer's suggestion. Each try still logs one `STO_DISK_FULL` error line from
   `storage_error` (sqlite.py logs at every raise). The worker's own line is written once.
4. **S1-F3, corruption.** A halted corpus stays halted until the worker process restarts. There
   is no in-process un-halt, because `doctor` and restore are M1. The release at halt writes
   nothing to `corpus.db`: no pending retry, no requeue, no WAL truncate. The job stays
   `running` with the old generation, and the next holder's step 6 recovers it. A
   `STO_DB_CORRUPT` from any other part of `_step` (a read in `_has_work`, a claim) also halts
   the corpus. This is a small extension beyond "finish/requeue", made so the loop does not
   spin and log on the same error at every tick.
5. **S1-F4.** The scan cannot see dynamic imports (`__import__`, `importlib.import_module`) or
   launches through `getattr`. These are not flagged.

## Commands run and results

| Command | Result |
|---|---|
| `uv run pytest -q tests/storage/test_jobs.py tests/storage/test_protocols.py -k "STO_197 or STO_167 or MST_090 or MST_093"` (before the F1 fix) | 7 failed (`TypeError`), 5 passed |
| `uv run pytest -q tests/storage/test_lease.py -k renewal_that_fails` (before the F2 fix) | 3 failed |
| `uv run pytest -q tests/storage/test_worker.py -k renewal_on_a_busy` (before the F2 fix) | 1 failed (`'STO_DB_BUSY' != 'lost:1'`) |
| `uv run pytest -q tests/storage/test_worker.py -k STO_288` (before the F3 fix) | 3 failed, 1 passed (the existing disk test) |
| `uv run pytest -q tests/storage/test_worker.py -k MST_020` (before the F4 fix) | 1 failed, 3 passed |
| `uv run pytest -q tests/storage tests/platform` | 372 passed, 1 deselected (172 s, macOS) |
| `uv run pytest -q tests/storage/test_worker.py -k MST_020` | 4 passed |
| `uv run pytest -q --ignore=tests/storage --ignore=tests/platform` | 742 passed, 2 deselected |
| `uv run python tools/trace_check.py --milestone M0` | untested: 0 |
| `uv run ruff check` | All checks passed |
| `uv run ruff format --check` | 192 files already formatted |

Nothing was run on Windows or Linux. The new worker tests are not marked `slow`. Their timing
assertions have margins: three tries in 3.2 s, where the next try falls at about 6 s and the old
code made about 7. They use the existing `FAST` settings: a 2 s election poll and a 0.5 s tick.

## Requirement IDs covered by passing tests

STO-053, STO-167, STO-195, STO-197, STO-198, STO-288, STO-191 (yield while a change is pending),
MST-020. No mapped test name changed, so the plan's requirement map was not edited.
