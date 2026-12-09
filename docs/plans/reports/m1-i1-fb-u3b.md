# M1 I1 FB-U3b: fixes for review U3b (Tasks 9, 10 and 12, process tests)

Task: fix batch FB-U3b of `docs/plans/reviews/m1-i1-u3b-process-tests.md` (findings U3b-F1, F2,
F3 and F5; U3b-F4 was accepted in the audit). Reports of the reviewed tasks:
`docs/plans/reports/m1-i1-task-09.md`, `-10.md`, `-12.md`; plan
`docs/plans/2026-12-06-m1-i1-test-ci-foundation.md`. Only tests changed; no product code, plan,
spec or kickoff.

## Method

One scratch worktree at HEAD (`git worktree add --detach`, removed afterwards) held one planted
fault at a time. Its tests ran with the project's interpreter and `PYTHONPATH` at the worktree's
`src` (checked: `retrellysrag.storage.worker` was imported from the worktree; the worker child
processes inherit the path). Each fault was run against the tests as committed ("HEAD tests")
and against the changed test copied in ("new tests"); each plant was reverted from
`git show HEAD:<path>` before the next.

## Findings

| Finding | Change | Fault planted | HEAD tests | New tests |
|---|---|---|---|---|
| U3b-F1 | New `tests/storage/test_worker_relocation.py::test_acquire_follows_a_relocation_the_refresh_missed__STO_155`. A `_Runner` driven by hand: one `_refresh` (the corpus served at A), a job due at once, the relocation (`relocate`, P5's move in short), then `_step`. Asserts the first step returns `none` with no `try_acquire` call (spied, with the path the corpus is served at), no token and the record at B; the second step takes the lease once (generation = mover's + 1), runs the job at B (`succeeded` there, still `queued` at A), and no "fenced write refused" line is logged | `_acquire`'s `self._follow(state, record)` / `return False` replaced by `pass` | 5 passed (`-n 4`) | red: `assert [PosixPath('<tmp>/data home é/corpora/alpha')] == []` (the lease was tried for A) |
| U3b-F2 | `tests/storage/test_worker.py`: `suspend_between_writes` suspends the holder at a unit's start, then `busy_databases` runs one `BEGIN IMMEDIATE` at `timeout=0` on `registry.db` and on `corpus.db`, rolled back at once (only `SQLITE_BUSY` counts; any other error is raised). If one is busy the holder is resumed and suspended at the next unit, at most `STALL_TRIES = 3` times (units 2, 3, 4), then the test fails naming each unit and its busy database. The 90 s wait became two waits with their own messages: the successor takes the lease (30 s) and the successor finishes the job (30 s); on a timeout the message adds the busy databases then, the lease holder against the stalled one, the job state and the units done | see the table below | see below | see below |
| U3b-F3 | `tests/storage/test_vecfile.py::test_search_rebuild_request_never_waits_for_a_writer__STO_230__STO_055`: `vecfile._open_nowait` is wrapped so the connection records `PRAGMA busy_timeout` when the request's own statement (`_ENQUEUE_NOWAIT_SQL`) runs; asserts `[0, 0]` (the busy request and the next search's). The 2 s bound stays | `nowait_write` sets `PRAGMA busy_timeout = 1000` instead of `0` | 1 passed in 1.34 s | red: `assert [1000, 1000] == [0, 0]` |
| U3b-F5 | `tests/storage/test_maintenance.py`: `corpus_meta` left `_REBUILT` and is compared except the rows in `_REBUILT_META`: `lease_generation` (STO-197, raised by a new holder at step 6), `keyword_options` (STO-097, STO-283: written in the swap), `keyword_rebuild` (STO-283: the progress row) and `keyword_rebuild_pending` (STO-255, deleted by the swap). A precondition asserts `corpus_uid`, `corpus_id` and `artifact_seq_high` are among the compared rows. The rows compared in the run: `artifact_seq_high`, `corpus_id`, `corpus_uid`, `created_at`, `min_compatible_version`, `schema_version` | (a) the keyword swap also runs `UPDATE corpus_meta SET value = CAST(value AS INTEGER) - 1 WHERE key = 'artifact_seq_high'`; (b) it appends `-x` to `corpus_id` | (a) 1 passed; (b) 1 passed | (a) red: `corpus_meta` differs, `('artifact_seq_high', '0')` against `'1'`; (b) red: `('corpus_id', 'alpha-x')` against `'alpha'` |

### U3b-F2, the planted suspend inside a write

The plant is in the scratch worktree's `tests/support/job_kinds.py`: with `PLANT_HOLD` set, the
holder's job thread opens `registry.db` (or `corpus.db`) and holds `BEGIN IMMEDIATE` from before
it writes the unit's key until after the unit's sleep, at unit 2 only (`-first`) or at every unit
(`-always`). The first suspend, which the key triggers, therefore lands inside a write of that
database every time, the state the heartbeat's write would leave.

| Plant | Test | Result |
|---|---|---|
| none | HEAD | passed, 6.9 s |
| registry, unit 2 | HEAD | **red after 91.8 s**: `timed out after 90 s waiting for the successor` (the hang the review describes; nothing names the cause) |
| registry, unit 2 | new | passed, 6.9 s (busy at unit 2, resumed, suspended at unit 3) |
| corpus, unit 2 | new | passed, 6.9 s |
| registry, every unit | new | red in 2.5 s: `the holder was inside a write at every suspend (unit, busy databases): 2: registry.db, 3: registry.db, 4: registry.db` |
| corpus, every unit | new | red in 2.5 s: the same, naming `corpus.db` |
| registry, unit 2; the probe removed (`busy = []`) | new | red in 31.6 s: `timed out after 30.0 s waiting for the successor to take the lease the stalled holder let lapse; suspended at unit 2; busy databases: registry.db; lease holder wk_... (the stalled one: wk_...); job running, units done 2 of 5` |
| corpus, unit 2; the probe removed | new | red in 35.3 s: `timed out after 30.0 s waiting for the successor to finish the job; suspended at unit 2; busy databases: corpus.db; lease holder wk_... (the stalled one: wk_...); job running, units done 2 of 5` |

## Guards and branches added (test code)

| Guard or branch | For | Test | Mutant it fails on |
|---|---|---|---|
| Probe after the suspend, resume and re-suspend when busy | U3b-F2: a suspend inside a registry or corpus write | `test_stalled_holder_stops_when_resumed__STO_195__MST_092` with the unit-2 hold | probe removed: red in 31.6 s (registry) and 35.3 s (corpus), table above |
| Bound of 3 tries, failure names the database | a holder always inside a write | same, with the every-unit hold | the message names `registry.db` or `corpus.db` |
| Fail-fast waits with diagnostics | a hang after a clean suspend | same | the probe-removed runs show the 30 s message |
| `busy_timeout` read at the statement | U3b-F3 | STO-230 test | 1000 ms busy timeout: red |
| `corpus_meta` compared minus four keys | U3b-F5 | STO-001 test | `artifact_seq_high` lowered; `corpus_id` changed: both red |
| No `try_acquire` while the corpus is served at the old path | U3b-F1 | new STO-155 test | `_acquire`'s guard removed: red |

`busy_databases` raises any error other than `SQLITE_BUSY` (an unknown error is not taken as
busy); no plant shows that branch.

## Requirement IDs covered by passing tests

STO-155 (new test), STO-195 and MST-092 (the stalled-holder test), STO-230 and STO-055 (the
no-wait search test), STO-001 (the derived-files test). All pass.

## Files changed

`tests/storage/test_worker_relocation.py`, `tests/storage/test_worker.py`,
`tests/storage/test_vecfile.py`, `tests/storage/test_maintenance.py`,
`docs/plans/reports/m1-i1-fb-u3b.md`. `tests/support/worker_kit.py` was not needed.

## Commands and results

| Command | Result |
|---|---|
| `uv run pytest <the four files> -n 8 --junitxml=...`, five times | 5 of 5 exit 0, 107 passed each, 20.3 to 21.3 s; the stalled-holder test 6.8 to 7.0 s |
| `uv run pytest <the four files> -n 4` beside 16 CPU-bound processes (18 logical cores; the one-minute load average had reached 7.5 at the end of the 32 s run) | exit 0, 107 passed in 32.0 s |
| `uv run python tools/test_budget.py` on the loaded JUnit file; on the five `-n 8` files | `0 unmarked tests over the 2.0 s budget` both times; exit 0 |
| `uv run ruff check` | All checks passed |
| `uv run ruff format --check` | 276 files already formatted |
| `uv run pytest` | 1,995 passed in 67.7 s, exit 0 |
| `uv run pytest --serial` | 7 passed, 1,998 deselected, exit 0 |
| `uv run --isolated --python 3.12 pytest` | 1,995 passed in 72.6 s, exit 0 |
| `uv run python tools/trace_check.py --milestone M0` | untested: 0 |
| `uv run python tools/trace_check.py --milestone M1 --phase P1 --phase-map docs/plans/2026-11-29-m1-phases.md` | untested: 0 |
| `uv run python tools/trace_check.py --milestone M1 --phase I1 --phase-map docs/plans/2026-11-29-m1-phases.md` | untested: 1 (RDM-225, as expected; exit 1 as before) |

## Deviations and assumptions

- U3b-F2's plant holds the write lock from the holder's job thread, not from inside the
  heartbeat's own write. A plant in the heartbeat cannot be made to coincide with the suspend
  every time (the heartbeat writes once a second, the suspend follows the unit's key), while the
  job-thread hold makes the first suspend land inside a `registry.db` write every time; the lock
  state at the suspend (a write transaction open in the suspended process) is the same. STO-195:
  "A write transaction the old holder began before that holds the corpus write lock".
- U3b-F2 retries at units 2, 3 and 4 of 5 (`STALL_TRIES = 3`), so the test fails only when three
  suspends in a row land inside a write, each a window of milliseconds per second.
- U3b-F2's two 30 s waits replace one 90 s wait. The successor needs one lapse (3 s, `timing.py`)
  and a poll to take the lease, then at most three units of 0.5 s; the run took 6.8 to 7.0 s in
  all, loaded or not.
- U3b-F1 drives `_Runner._refresh` and `_step` directly, as the halted-corpus test in the same
  file does and as the review suggests; marked `process`, not `slow` (0.2 s).
- U3b-F5 excludes `lease_generation` although in this test the worker already holds the lease
  before the rebuild: STO-197 lets a new holder raise it, and a lease change during the rebuild
  would not be a loss of information.

## CH rows proposed

None: no plan, spec or kickoff text changed.

## Not completed

Nothing. Windows and Linux runs were not possible here; CI runs them.
