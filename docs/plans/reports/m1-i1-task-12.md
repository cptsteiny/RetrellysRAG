# M1 I1 Task 12: vector-file, rebuild and slot files

Task 12 of `docs/plans/2026-12-06-m1-i1-test-ci-foundation.md`. It covers `test_vecfile.py`,
`test_rebuild.py` and `test_slots.py` under `tests/storage/`, working from their sections of
`test-audit-storage-data.md` and `test-audit-storage-concurrency.md`. It also does Task 8's open
item 2: the helpers that `test_lease_start_checks.py` imported from `test_rebuild.py` moved to
`tests/support/rebuild_kit.py`. Worked alone in these files, with Tasks 9, 10 and 13 running in
the same tree at the same time.

## Summary

| Item | Result |
|---|---|
| The three files, call-phase sum at `-n 8` | 78.0 s (90 tests) before; 43 to 47 s (94 tests) after |
| The three files, wall time at `-n 8` | 18.0 s before; 14.8 s after |
| Planted faults | 35 run. 33 turn the new tests red. Two first tries were equivalent mutants and were replaced (R3 by R3b, R5 by R5a and R5b) |
| Timing scan on the five files | `no offenders` (before: 13 offenders) |
| Ten runs at `-n 8` (four files, 104 tests) | 10 of 10 passed; `tools/test_budget.py` exit 0 on each |
| Python 3.12 run of the four files | 104 passed |
| Whole suite | `uv run pytest` 1991 passed; `--serial` 7 passed; 3.12 run 1991 passed |
| Trace check | M0 untested 0; M1 P1 untested 0; M1 I1 untested 1 (RDM-225), the same as before |

## Items handed over, and how each was met

| Item | How it was met | Test that shows it |
|---|---|---|
| The six lease-process (`penv`) tests in `test_vecfile.py` | The local `LockProbe` and `acquire_after_lapse` were removed. `ProcEnv` now builds on `LeaseEnv` (`lease_kit`). The tests use `lease`, `take_over`, `acquire`, `sql`, `wait_beats` and `LockProbe.never_takes(PROBE_TRIES)`, so they count misses instead of timing them. Test (b) was merged into (a), so five tests remain. The four that wait for a lapse or a heartbeat are marked `slow` | V5, V8a, V8b, V11 and V12 below |
| STO-122: 100,000 single-row inserts | A new `insert_vectors` helper writes 500 rows per multi-row `INSERT`, and `n` is now 20,000. The memory bound scales with `n`, as the audit notes | V3 |
| STO-121: 750 table reads | `check(stage)` reads `stored(env)` once per stage, and `brute(..., rows=)` reuses it | V2 |
| Fixed sleeps of 2 and 3 s in `test_rebuild.py` | `unit_reads_inside_its_transaction` waits on a trace callback for the other store's `BEGIN IMMEDIATE`. `vector_jobs_wait_for_the_lock` counts runner steps with `WorkerSteps.wait(2)` | R5a, R5b, R6 |
| `idle_exit_s` of 1 to 3 s in about seven tests | A new `worker_until(env, done, what=)` runs the loop with no idle exit and stops it as soon as the job is settled. The `worker_run` default is now `timing.IDLE_EXIT_S` | R3b, R4a to R4c, R7, R8, R9, R10, R11 |
| Duplicate holder-process tests in `test_slots.py` | `killed_holder_frees_the_slot` was merged into `try_take_none_while_another_process_holds_the_slot`, and `default_is_one_slot` into `two_objects_of_one_process_share_the_limit` | S1, S2 |
| `run_py_pool` (audit item 6) | Declined; see "Deviations" | none |
| Task 8 open item 2 (14 names imported from `test_rebuild.py`) | The 14 names now live in `tests/support/rebuild_kit.py`. In `test_lease_start_checks.py`, only the import block changed (ruff moved it into sort order: 6 lines in, 6 out) | That file: 10 passed in each of the 20 runs |
| Task 11's template | `make_corpus` replaces `create_corpus` in `test_vecfile.py` (the `make` fixture), in `test_slots.py`, and in `test_rebuild.py` through `KEnv(template=True)` | The whole files |

## Files

| File | Change |
|---|---|
| `tests/support/rebuild_kit.py` | New. Holds the 14 moved names: `BASE`, `FP`, `WAIT_S` (re-exported from `lease_kit`), `KEnv`, `block_text`, `rowids`, `table_names`, `scored`, `job_of`, `spy_checkpoints`, `run_job`, `migrations_with_rebuild`, `use_scripts` and `worker_run`. Adds `WEIGHTS` and `worker_until`. `KEnv` gained `template=False`: when true it copies the template through `make_corpus`; otherwise it calls `registry.create_corpus`, as before |
| `tests/storage/test_lease_start_checks.py` | Import block only |
| `tests/storage/test_rebuild.py` | Uses the kit. The two worker-loop sleeps were replaced. Seven tests use `worker_until` instead of fixed idle exits. Seed sizes were cut (STO-283 job test, derived test). The batch-zero test was merged into a parametrized round-trip test. The error-class test is marked `slow` |
| `tests/storage/test_slots.py` | Two merges. Uses `make_corpus`. The cross-corpus test is marked `slow`, takes its timing from `timing.worker_overrides`, and has no `time.sleep(1.0)` |
| `tests/storage/test_vecfile.py` | Bulk inserts. The matrix is cached per stage. The row-estimate test is parametrized. Thread waits are deterministic. The `penv` tests use `lease_kit` |
| `docs/plans/reports/m1-i1-task-12.md` | This report |

## Requirement IDs covered by passing tests

The test names in the three files still name these IDs; none was lost (checked by name
extraction against `HEAD`):

- MST-019
- STO-051, STO-052, STO-055, STO-061, STO-093, STO-097, STO-103, STO-104, STO-107, STO-110,
  STO-111, STO-112, STO-113, STO-114, STO-115, STO-116, STO-117, STO-120, STO-121, STO-122,
  STO-123, STO-125, STO-140, STO-151, STO-162, STO-163, STO-195, STO-198, STO-230, STO-279,
  STO-280, STO-281, STO-282, STO-283, STO-284, STO-288, STO-343
- TIR-028

### Removed test names

| Removed name | Where its checks went |
|---|---|
| `test_holder_gets_lock_at_heartbeat_then_checks_then_publishes__STO_343__STO_111` | Part (b) of `test_holder_without_os_lock_writes_no_file__STO_343__STO_230` |
| `test_row_estimate_and_priority_names__TIR_028` | `test_row_estimate_counts_batches__TIR_028` |
| `test_keyword_rebuild_batch_of_zero_counts_as_one__STO_283` | The last case of `test_keyword_rebuild_rows_round_trip__STO_283__STO_097` |
| `test_killed_holder_frees_the_slot__STO_163` | `test_try_take_none_while_another_process_holds_the_slot__STO_163` |
| `test_default_is_one_slot__STO_163` | `test_two_objects_of_one_process_share_the_limit__STO_163` |

No requirement map names these five; the RDM-203 tests pass.

## Red run (step 1)

The timing scan on the `HEAD` copies of the three files exits 1 with these offenders:

```
tests/storage/test_rebuild.py:84: dict: {'data__worker__heartbeat_s': 1, 'data__worker__lapse_s': 3, 'data__worker__election_poll_s': 1}
tests/storage/test_rebuild.py:340: default: 1.0
tests/storage/test_rebuild.py:574: keyword: idle_exit_s=2
tests/storage/test_rebuild.py:608: keyword: idle_exit_s=3
tests/storage/test_rebuild.py:661: keyword: idle_exit_s=3
tests/storage/test_rebuild.py:1632: keyword: idle_exit_s=2
tests/storage/test_rebuild.py:1661: keyword: idle_exit_s=3
tests/storage/test_slots.py:211: keyword: data__worker__heartbeat_s=1
tests/storage/test_slots.py:212: keyword: data__worker__lapse_s=3
tests/storage/test_slots.py:213: keyword: data__worker__election_poll_s=2
tests/storage/test_vecfile.py:1887: keyword: data__worker__heartbeat_s=int(HEARTBEAT_S)
tests/storage/test_vecfile.py:1888: keyword: data__worker__lapse_s=int(LAPSE_S)
tests/storage/test_vecfile.py:1889: keyword: data__worker__election_poll_s=2
```

After the change, `uv run python tests/tools/test_timing_scan.py` on the five files prints
`no offenders` and exits 0. `PENDING` in the scan was not edited.

The behavioural red runs are in the next section. Each fault is a one-text substitution in
`src/` (its match count was checked to be 1), run in a detached scratch worktree at `HEAD`.
That worktree was removed afterwards.

## Planted faults

"Old" is the `HEAD` version of the same test against the same fault.

### `test_rebuild.py`

| Id | Fault in `src/` | New test result | Old test |
|---|---|---|---|
| R1a | `rebuild.py`: unit range `BETWEEN ? AND ?` changed to `>= ? AND < ?` | `rebuild_keyword_index_job`: `assert 340 == 343` | red (`3490 == 3493`) |
| R1b | `rebuild.py`: batch doubled | 6 red (the job test and every round-trip case): `5 == 7` checkpoints | n/a |
| R2 | `rebuild.py`: clamp `max(1, …)` changed to `max(2, …)` | round-trip batch-0 case: keys `r0:3 != r0:2` (rerun after parametrizing: 1 failed, 4 passed) | red (batch-zero test) |
| R3 | `rebuild.py`: `if ctx.done(key): continue` skipped | **passed**: equivalent mutant. `SqliteJobQueue.checkpoint` skips a done unit itself (`jobs.py`, "if done") | passed |
| R3b (replaces R3) | `worker.py` `_JobContext.done` returns False, and `jobs.py` checkpoint `if done:` changed to `if False:` | `resumes_after_kill`: `'failed' == 'succeeded'` | red |
| R4a | `worker.py`: busy not mapped to retry | `error_classes`: `'failed' == 'succeeded'` (0.4 s) | red (4.2 s) |
| R4b | `worker.py`: disk full not mapped to pause | `('failed', None) == ('paused', 'disk')` | n/a |
| R4c | `worker.py`: corrupt not mapped | `'corpus database corrupt' in caplog` fails | n/a |
| R5 | `keyword.py` `dual_write` covered check | **passed**: equivalent for this test, because `remove()` deletes from the new tables whenever a rebuild row exists | passed |
| R5a (replaces R5) | `keyword.py` `remove()`: new-table delete skipped | `unit_reads_inside`: `5 not in rowids(chunk_fts_new)` fails | red |
| R5b (replaces R5) | `sqlite.py` `_begin_immediate` runs `BEGIN` (deferred) | `unit_reads_inside`: the other writer's commit gets `STO_DB_BUSY` | red |
| R6 | `worker.py` `_claimable_kinds` returns every kind (vector jobs claimed without the lock) | `vector_jobs_wait`: `'succeeded' == 'queued'` | red |
| R7 | `rebuild.py`: `JobStopped` changed to `RuntimeError` | `stopped_without_lock_requeued`: IndexError (no requeue) | n/a |
| R8 | `rebuild.py`: publish path disabled | `publishes_when_file_has_room`: `.2.vec != .1.vec` | n/a |
| R9 | `rebuild.py`: no vector rebuild enqueued by `rebuild_derived` | `rebuild_derived`: kinds list lacks `rebuild_vector_file` | n/a |
| R10 | `worker.py`: claim with `kinds=None` | `production_kinds`: `KeyError('no_such_kind')` | n/a |
| R11 | `jobkinds.py`: no-op `history_unsearchable` handler | `history_unsearchable`: `isdisjoint` false | n/a |

### `test_slots.py`

| Id | Fault | New test result | Old test |
|---|---|---|---|
| S1 | `slots.py`: `try_take` ignores the OS lock | `try_take_none_…`: `0 is None` | n/a |
| S2 | `keys_m0.py`: default `max_cpu_heavy_jobs` 2 | `two_objects_…`: `1 is None` | red (`default_is_one_slot`) |
| S3a | `worker.py`: `skip_cpu_heavy=False` | `cpu_heavy_limit_across_corpora`: `2 == 1` running | n/a |
| S3b | `worker.py` tick = `2 * poll_s` (the FB13b-F3 mutant: twice the stated interval) | red 3 of 3 runs: elapsed 3.98, 3.95, 3.86 s against `POLL_S + 1.0 = 3.0` | n/a |

### `test_vecfile.py`

| Id | Fault | New test result | Old test |
|---|---|---|---|
| V1 | `jobs.py` `row_estimate` floor instead of ceiling | `(50,7,8)`: `items 7 == 8` | red |
| V2 | `vecfile.py`: delta not merged in exact search | STO-121 `('delta', 100)` lists differ | red |
| V3 | `vecfile.py`: per-query float16→float32 conversion | STO-122: `8452906 < 0.1*20000*64*4` fails | red (100k) |
| V4 | `vecfile.py`: capacity check removed | `vector_file_checks`: `appended 1 == 0` | n/a |
| V5 | `vecfile.py` `write_lock` a no-op | 3 red: `release_hook_registered_once` (`[True, True] == [False, True]`), `resumed_lock_owner`, `lock_not_freed` | red |
| V6 | `vecfile.py`: per-space rebuild lock removed | `rebuilds_serialised`: "the second rebuild did not wait for the first" | red |
| V7 | `sqlite.py`: search keeps the busy timeout (the test sets 10,000 ms) | `search_rebuild_request_never_waits`: waited 10.44 s, bound 2.0 | red (3.14 s, bound 0.5) |
| V8a | `lease.py` `file_writes_allowed` ignores lock flags | `holder_without_os_lock`: `not os_lock_held` fails | red |
| V8b | `lease.py`: lock hooks run on the heartbeat thread | `holder_without_os_lock` part (b): heartbeat-thread hook list not empty | red (old (b) test) |
| V11 | `vecfile.py`: stalled-rebuild lock re-check removed | `stalled_rebuild`: no `stopped` line | n/a |
| V12 | `lease.py`: write-time renewal skipped | `file_write_renews`: `beat_at > stale` fails | n/a |

The rerun after the late parametrization of the round-trip test (R1b, R2, R4a) was in a fresh
scratch worktree, removed afterwards.

## Guards and branches the task adds

| Guard (in tests) | Why | Covered by | Mutant it fails on |
|---|---|---|---|
| `worker_until` asserts the loop stopped, raised nothing and reached `done` | A loop that ends early would pass a check that only reads state | every `worker_until` test | R7, R8, R10 (loop raised or ended before `settled`) |
| `settled(env, job_id, *states)` waits for a final state, then the test asserts the state it wants | A wait that accepts `failed` must not pass a test that wants `succeeded` | R4a to R4c | R4a (`failed` read and refused) |
| `unit_reads_inside`: `began` and `blocked` asserted | A wait that times out must not count as a blocked writer | R5b | R5b |
| `rebuilds_serialised`: a spied lock sets `second_waits` when the second rebuild finds the lock taken | Replaces a negative `wait(1.0)` with a positive event | V6 | V6 |
| `release_hook_registered_once`: non-blocking acquire from another thread, `[False, True]` | Replaces a negative `wait(0.5)` | V5 | V5 |
| `cpu_heavy_limit_across_corpora`: bound `POLL_S + 1.0` with `POLL_S = 2 * ELECTION_POLL_S` | STO-163 "starts within `election_poll_s`" | S3b | tick of `2 * poll_s` (3 of 3) |

## Commands and results

| Command | Result |
|---|---|
| `uv run python tests/tools/test_timing_scan.py` (five files) | `no offenders`, exit 0 |
| `uv run ruff check` | All checks passed |
| `uv run ruff format --check` | 276 files already formatted |
| `timeout 600 uv run pytest -n 8 -p no:cacheprovider -q --junitxml=… <four files>`, ten times, after the last edit | 10 of 10: 104 passed, 10.8 to 13.7 s each |
| `uv run python tools/test_budget.py <each JUnit file>` | exit 0 on all ten ("0 unmarked tests over the 2.0 s budget") |
| `uv run --isolated --python 3.12 pytest <four files>` | 104 passed in 15.6 s |
| `timeout 900 uv run pytest` | 1991 passed in 80.2 s |
| `timeout 900 uv run pytest --serial` | 7 passed, 1994 deselected |
| `timeout 900 uv run --isolated --python 3.12 pytest` | 1991 passed in 87.5 s |
| `uv run python tools/trace_check.py --milestone M0` | untested 0 |
| `… --milestone M1 --phase P1 --phase-map docs/plans/2026-11-29-m1-phases.md` | untested 0 |
| `… --milestone M1 --phase I1 --phase-map …` | untested 1 (RDM-225), the same as before |

The first batch of ten runs was made before the round-trip test was parametrized and before
`error_classes` was marked `slow`. The tree was then loaded by three other agents (load
average about 3.5). That batch passed 10 of 10 (100 passed each), but `test_budget.py` exited
1 on seven runs:

- `error_classes`: 1.75 to 3.43 s, over budget five times. Now marked `slow`: four worker loops,
  one per error class.
- The unparametrized `rows_round_trip`: 2.14 and 3.61 s. It is now five cases of 0.23 to 0.34 s
  each.
- Six `test_lease_start_checks.py` tests (Task 8's; only their imports changed here). They are
  reported in "Open items", not fixed.

### `slow` markers

| Test | Time per run (10 runs) | Why it stays slow |
|---|---|---|
| `resumed_lock_owner` | 7.4 to 7.7 s | Two lapses of `LAPSE_S` |
| `stalled_rebuild` | 4.3 to 5.0 s | One lapse |
| `holder_without_os_lock` (merged) | 4.3 to 4.5 s | One lapse |
| `error_classes` | 1.8 to 2.6 s | Over budget under load |
| `cpu_heavy_limit_across_corpora` | 1.8 to 2.1 s | Two worker processes and a 2 s poll |
| `lock_not_freed` | 1.7 to 1.9 s | Waits one heartbeat, at the budget's edge |
| `seq_protocol` | 1.2 to 1.3 s here | Already marked `slow` at `HEAD`; kept for the two 100,000-append child processes on 2-core runners |

## Deviations and assumptions

1. `run_py_pool` was not added. Audit item 6 asks for it "in the multi-holder slot tests".
   After the merges, each slot test starts at most one holder child, and the cross-corpus test's
   two worker `Popen`s do not block one another. A pool would not shorten any test.
2. Some audit items were kept, not changed:
   - The penv tests were not shortened below one lapse. Task 8's plan text says "counts and
     merged tests, not from shorter lapses", and float timing keys would need a spec 12 change.
   - The `production_kinds` shape half stays; the audit says "Kept".
   - The capacity test is unchanged. The audit calls it moderate, and it runs in 1.0 to 1.3 s.
3. `worker_run`'s default `idle_exit_s` is now `timing.IDLE_EXIT_S` (0.5) instead of 1.0, to
   satisfy the scan. `test_lease_start_checks.py` calls it without the argument. Its 10 tests
   passed in all 20 runs and on 3.12.
4. `KEnv(template=True)` is used only by `test_rebuild.py`. `test_lease_start_checks.py` creates
   an env after `use_scripts(0003)`. A template copy would migrate to version 3 on open and
   write `keyword_rebuild_pending`, so the default stays `create_corpus`.
5. STO-283 score tolerance: at 340 rows the rebuilt BM25 scores differ by up to 0.12 %, so the
   tolerance changed from 1e-3 to `3 / len(wanted)`. The test still asserts the same document
   order and set. R1a and R1b show it is still red when rows go missing.
6. STO-163's slot test keeps a 2 s election poll (`POLL_S = 2 * timing.ELECTION_POLL_S`)
   rather than `timing.ELECTION_POLL_S`. With a 1 s poll, the FB13b-F3 mutant (a tick of twice
   the poll) would land inside the `+1.0` margin. S3b shows the 2 s poll catches it.
7. STO-230 no-wait bound widened from 0.5 to 2.0 s (`NO_WAIT_S`), as the audit proposes. The
   test's busy timeout is now 10 s, so a waiting search (V7: 10.44 s) is five times the bound.
   The `serial` marker was removed: the bound no longer needs an unloaded machine, and the ten
   `-n 8` runs passed.
8. `ProcEnv.store` is an attribute that shadows `LeaseEnv.store()`, a method.
   `ProcEnv` never calls the base method, but the shadowing is a trap; see "Open items".

## Open items

| Item | Proposed change | Why not here |
|---|---|---|
| `tests/support/lease_kit.py` | `LeaseEnv` builds its corpus with `registry.create_corpus`; switch it to `make_corpus` (this is Task 8's open item 3). Rename the base `store()` method, or let subclasses name their store differently, so `ProcEnv.store` does not shadow it | Not my file |
| `tests/support/timing.py` | Add a named `SLOT_POLL_S = 2 * ELECTION_POLL_S`, with the FB13b-F3 reason, so `test_slots.py`'s `POLL_S` and any later election-bound test share it | Not my file |
| Database fixtures | None needed | n/a |
| `make_artifact` (`tests/tiers/test_indexing.py`) | `test_rebuild.py` and `test_lease_start_checks.py` still import it from a test file; move it to `tests/support` (Task 11 open item) | Task 13's file |
| `docs/plans/2026-11-29-m1-p1-storage-core.md`, about line 3311 | The P1 plan names `test_holder_gets_lock_at_heartbeat_then_checks_then_publishes__STO_343__STO_111`, now part (b) of `test_holder_without_os_lock_writes_no_file__STO_343__STO_230`. It is not a map row (RDM-203 passes), and a finished plan's task text is not reworded (`.claude/rules/plans.md`), so no change is proposed | Noted for the reviewer |
| `test_lease_start_checks.py` under load | `hook_errors`, `worker_registers_the_hooks`, `lease_lost_in_a_hook_gives_the_lease_up`, `odd_seq_file_rebuilt_when_lock_held`, `moved_original_restored_after_a_day` and `migration_rebuild_enqueued_never_run_in_open` went over 2 s in some loaded runs (2.6 to 4.0 s). They are unmarked | Task 8's file (only imports changed here) |
| `test_vecfile.py` STO-111 `seq_protocol` | Measure on a hosted 2-core runner, then decide whether `slow` can go | Needs CI |

## Proposed CH rows

None: no plan, spec or kickoff was edited.

## Not completed

Nothing in scope.
