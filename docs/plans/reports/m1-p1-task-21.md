# M1 P1 Task 21: Rebuilds, orphan collection and lease-start checks

Plan: `docs/plans/2026-11-29-m1-p1-storage-core.md`, Task 21 (wave 6). Implementer report.

## Status in one paragraph

Everything outside `src/retrellysrag/storage/worker.py` is built and tested. The plan's three
changes in `worker.py` (install the hooks where the worker builds its lease; call
`run_due_os_lock_hooks` before each claim and after each checkpoint; leave
`rebuild_vector_file` out of the claim while `file_writes_allowed` is false) were **not made**:
the dispatch forbids editing `worker.py` while another agent's work there is uncommitted. The
exact change is ready as a patch (section "The worker.py change, not applied"). In the real
tree, the 4 tests that verify those worker changes fail, for that reason only (listed below).
In a scratch copy of the tree with the patch applied, all 34 new tests pass on 3.13 and 3.12,
and so does the whole suite (section "Test results").

## Files

Created:

- `src/retrellysrag/storage/rebuild.py`: the three handlers, the enqueue helpers,
  `rebuild_derived`, `keyword_checks`, `corpus_lexical`, `register_lease_hooks`.
- `src/retrellysrag/engine/jobkinds.py`: `production_kinds()` and the history job's context
  builder.
- `tests/storage/test_rebuild.py` (24 tests), `tests/storage/test_lease_start_checks.py`
  (10 tests).
- `docs/plans/reports/m1-p1-task-21-worker.patch`: the `worker.py` change, not applied.
- `tests/support/rebuild_child.py`: two child processes (`kill-after`, `purge-hold`).

Changed:

- `src/retrellysrag/storage/maintenance.py`: `OrphanReport`, `ORPHAN_BATCH`,
  `collect_corpus_orphans`, `Maintenance.collect_orphans`, `rebuild_keyword_index`,
  `recover_moved_hook`, `vector_file_checks`; `collect_tmp` skips; `check_corpus` items 5 and 6
  additions; `check_data_home` reports moved objects apart.
- `src/retrellysrag/storage/protocols.py`: the four M1 methods on the `Maintenance` protocol
  (SR-26).
- `tests/storage/test_protocols.py`: `OrphanReport` added to `STORAGE_RESULT_TYPES`.

Not changed (forbidden by the dispatch): `storage/worker.py`, `tests/storage/test_epoch_guard_m1.py`,
`storage/vecfile.py`, `tests/storage/test_vecfile.py`, `tests/support/vec_writer.py`. The tests
use `vec_writer` children and monkeypatch `vecfile` names at run time only.

## The worker.py change, not applied

File: `docs/plans/reports/m1-p1-task-21-worker.patch`, a unified diff against `worker.py` as
it is in the tree now, with the other agent's uncommitted FB-10 changes (`git apply --check`
passes). Apply it with `git apply docs/plans/reports/m1-p1-task-21-worker.patch` once that
work is committed (if `worker.py` changes again first, the four hunks are small enough to redo
by hand). It changes four places:

1. Import `file_writes_allowed` and `run_due_os_lock_hooks` from `storage.lease`; a constant
   `_VECTOR_KIND = "rebuild_vector_file"`.
2. `_Runner.__init__`, after `on_release.append`: a function-local
   `from retrellysrag.storage.rebuild import register_lease_hooks` (local because `rebuild.py`
   imports `worker.py`) and `register_lease_hooks(self.lease, self.registry, self.cfg)`. The
   hook list becomes `[recover_moved, _collect_tmp, _passive, keyword_checks]`, `on_os_lock`
   `[vector_file_checks]`.
3. `_claim_and_run`, first lines: `run_due_os_lock_hooks(token)`; then
   `kinds = tuple(k for k in self.kinds if k != _VECTOR_KIND or file_writes_allowed(token))`,
   `return "none"` when empty, and `claim_next(..., kinds=kinds)`. `LeaseLost` from the call is
   caught by `_step`'s `except LeaseLost`; `STO_DB_CORRUPT` reaches `run()`, which halts.
4. `JobContext.checkpoint`, after `queue.checkpoint` and before `stop_reason`:
   `if self.lease_api is not None: run_due_os_lock_hooks(self.lease)`. `LeaseLost` there stops
   the job (`_run` catches it); `STO_DB_CORRUPT` halts.

The four tests that fail in the real tree until it is applied, each for the missing worker
change and nothing else (each passes in the scratch copy with the patch):

| Test | Why it needs the patch |
|---|---|
| `test_rebuild.py::test_vector_jobs_wait_for_the_lock_and_stop_without_failure__STO_113__STO_114` | claim leaves the kind out (RR-5) |
| `test_lease_start_checks.py::test_checks_wait_for_the_os_lock__STO_115__STO_116` | runner-side `run_due_os_lock_hooks`, claim filter, hook registration |
| `test_lease_start_checks.py::test_lease_lost_in_a_hook_gives_the_lease_up__STO_195` (worker part) | hook registration in the worker |
| `test_lease_start_checks.py::test_worker_registers_the_hooks__STO_190` | hook registration in the worker |

Observed without the patch (`test_checks_wait_for_the_os_lock`): a holder that took the lease at
step 5 without `worker.lock` claimed the queued `rebuild_vector_file` 243 times in 3 s, each
attempt stopping with `FileWritesStopped` and being requeued. That is the defect RR-5 prevents.

## The seven dispatch items

| Item | Handling | Test |
|---|---|---|
| 1. R1-F8 batch keys accept 0 | `data.keyword.rebuild_batch_ids` is read with `max(1, ...)` in the job and in `enqueue_keyword_rebuild` (and `row_estimate` already clamps); `data.vectors.rebuild_batch_rows` is clamped by Task 18's `vecfile` | `test_keyword_rebuild_batch_of_zero_counts_as_one__STO_283` |
| 2. R4-F8 one trigram value | `_first_unit` builds one `RebuildOptions`; `create_rebuild_tables` gets `KeywordOptions` made from it and `_write_state` writes the same object | `test_keyword_rebuild_rows_round_trip__STO_283__STO_097` asserts `chunk_trgm_new` exists exactly when the row says `trigram`, for all four option pairs, after every unit |
| 3. FB4-F2 round trip | `_write_state` writes JSON booleans and integers only; the swap writes `keyword_options` the same way | same test: every row read back through `rebuild_state`, and `keyword_options` through `recorded_options`, equal the values written |
| 4. R11-N1, R11-N4 | `collect_tmp` skips every `purge-*` file of a corpus's `tmp/` and every `*.vec.*.tmp` of `vectors/`; `check_corpus` (full) and `check_data_home` report `purge-*` names that do not match the moved-object pattern as `malformed_moved_original` | `test_collect_tmp_skips_vector_tmp_files__STO_279`, `test_check_data_home_reports_moved_objects_apart__STO_280`, `test_check_corpus_reports_moved_objects_and_awaiting_lock__STO_281` |
| 5. FB9-N1 | `_seed_orphans` places an object at its path with no `originals` row whose only version is `purged`; `collect_orphans` deletes it | `test_collect_orphans__STO_282__STO_103` |
| 6. Task 8 deviation 1 | Already fixed at the lease by FB-6 (R5-F1): `try_acquire` answers `held_elsewhere` for `LeaseLost` from `on_acquire` and `on_os_lock`. The hooks Task 21 registers let `LeaseLost` through (never swallowed). The runner-side `run_due_os_lock_hooks` calls of the patch sit inside `_step`'s `except LeaseLost` and inside handlers (stopped by `_run`). | `test_lease_lost_in_a_hook_gives_the_lease_up__STO_195`: lease part passes now; worker part needs the patch |
| 7. Spec 02 notes from FB-11 | `vecfile.vector_file_checks` is registered (through `Maintenance.vector_file_checks`, which opens and closes the store), not duplicated | the vector-check tests above |

## Requirement IDs and tests

| ID | Tests (all pass in the real tree unless marked "patch") |
|---|---|
| STO-097 | `test_keyword_options_change_enqueues_one_rebuild__STO_097`, `test_keyword_rebuild_trigram_off_drops_chunk_trgm__STO_283__STO_097`, `test_keyword_rebuild_rows_round_trip__STO_283__STO_097` |
| STO-093 | `test_keyword_rebuild_keeps_changes_between_units__STO_283__STO_093` |
| STO-103 | `test_collect_orphans__STO_282__STO_103` |
| STO-111, STO-113 | `test_odd_seq_file_rebuilt_when_lock_held__STO_111__STO_113`, `test_vector_rebuild_stopped_without_the_lock_is_requeued__STO_113`, `test_vector_rebuild_job_publishes_when_the_file_has_room__STO_113__STO_120`, `test_vector_jobs_wait_for_the_lock_and_stop_without_failure__STO_113__STO_114` (patch) |
| STO-114 | the last test above (patch) |
| STO-115, STO-116 | `test_checks_wait_for_the_os_lock__STO_115__STO_116` (patch) |
| STO-140 | `test_collect_orphans_keeps_a_locked_original__STO_282__STO_140` |
| STO-151 | `test_keyword_rebuild_swap_without_epoch_raise_is_refused__STO_283__STO_151` |
| STO-162 | `test_keyword_rebuild_resumes_after_kill__STO_283__STO_162` |
| STO-190 | `test_worker_registers_the_hooks__STO_190` (patch) |
| STO-195 | `test_lease_lost_in_a_hook_gives_the_lease_up__STO_195` (worker part: patch) |
| STO-255 | `test_migration_rebuild_enqueued_never_run_in_open__STO_255` |
| STO-257 | `test_m1_migration_rebuild_indexes_every_chunk__STO_257` |
| STO-279 | `test_collect_tmp_skips_vector_tmp_files__STO_279`, `test_moved_original_restored_after_a_day__STO_343__STO_279` |
| STO-280 | `test_check_data_home_reports_moved_objects_apart__STO_280` |
| STO-281 | `test_check_corpus_reports_moved_objects_and_awaiting_lock__STO_281` |
| STO-282 | `test_collect_orphans__STO_282__STO_103`, `test_collect_orphans_needs_the_fence__STO_282`, `test_collect_orphans_job__STO_282`, `test_collect_orphans_keeps_a_locked_original__STO_282__STO_140`, `test_enqueue_helpers_classes__STO_282__STO_283`, `test_production_kinds__STO_283__STO_282`, `test_history_unsearchable_production_kind__STO_282` |
| STO-283 | `test_rebuild_keyword_index_job__STO_283`, `test_lexical_change_during_rebuild_restarts_it__STO_283`, `test_keyword_rebuild_keeps_changes_between_units__STO_283__STO_093`, `test_keyword_rebuild_unit_reads_inside_its_transaction__STO_283`, `test_failed_or_cancelled_rebuild_is_reenqueued_at_acquire__STO_283`, `test_rebuild_job_error_classes__STO_283__STO_288`, `test_keyword_rebuild_batch_of_zero_counts_as_one__STO_283`, and the round-trip and kill tests |
| STO-284, MST-019 | `test_rebuild_derived_gives_same_results__STO_284__MST_019` |
| STO-288 | `test_rebuild_job_error_classes__STO_283__STO_288`, `test_hook_errors__STO_288` |
| STO-343 | `test_moved_original_restored_after_a_day__STO_343__STO_279` |

## Error classes at the boundaries this task adds

| Boundary | Error | Class | Test |
|---|---|---|---|
| The three handlers | `STO_DB_BUSY` | retry: propagates, worker requeues (Task 10) | `test_rebuild_job_error_classes` (swap raises once; job `succeeded`, `crash_resumes` 0, no dead letter) |
| The three handlers | `STO_DISK_FULL` | pause, `pause_reason = disk` | same test |
| The three handlers | `STO_DB_CORRUPT` | halt the corpus (job left `running`, nothing written) | same test |
| The three handlers | `LeaseLost` (fence raised between units) | stop; a later generation finishes from the checkpoints | same test |
| `rebuild_vector_file` | `FileWritesStopped` | `JobStopped("preempt")`: requeued in a fenced write, no failure, no dead letter, `crash_resumes` unchanged; with the fence raised too, the requeue raises `LeaseLost` and recovery requeues (`crash_resumes` + 1) | `test_vector_rebuild_stopped_without_the_lock_is_requeued__STO_113` |
| Keyword unit or swap | progress row missing, or `covered_upto` not the one the unit follows | start over in that transaction | `test_lexical_change_during_rebuild_restarts_it__STO_283` |
| `collect_orphans`, originals deletion | sharing error | file retry rule (6 tries, 5 sleeps in [0.05, 0.2]); then `kept`, one warning, next collection retries | `test_collect_orphans_keeps_a_locked_original` |
| `collect_orphans` | `LeaseLost` at the start | nothing touched | `test_collect_orphans_needs_the_fence__STO_282` |
| `on_acquire` hooks (`recover_moved`, `keyword_checks`) | `RagError` other than `STO_DB_CORRUPT` | logged at warning; other hooks run; next acquire retries | `test_hook_errors__STO_288` (busy in each) |
| `on_acquire`, `on_os_lock` hooks | `STO_DB_CORRUPT` | propagates: `try_acquire` gives the lease back and raises; the worker halts | `test_hook_errors__STO_288`, `test_worker_registers_the_hooks__STO_190` (patch) |
| `on_acquire`, `on_os_lock` hooks | `LeaseLost` | propagates; `try_acquire` answers `held_elsewhere` | `test_lease_lost_in_a_hook_gives_the_lease_up__STO_195` |
| `recover_moved` hook | move back fails after the retry rule (sharing error, then `EIO`) | Task 22 logs one warning, keeps the file, the lease is kept; next acquire with the seam restored puts it back | `test_hook_errors__STO_288` |

## Red runs

1. All new tests before the code (real tree):

   ```
   ERROR tests/storage/test_rebuild.py
   E   ModuleNotFoundError: No module named 'retrellysrag.engine.jobkinds'
   ```

   (`test_lease_start_checks.py` imports from `test_rebuild.py` and from
   `retrellysrag.storage.rebuild`, so it fails the same way.)
2. At HEAD (970ff76) in a scratch worktree, with the two new test files copied in, the plan's
   two named tests:

   ```
   ImportError while importing test module '.../tests/storage/test_rebuild.py'.
   E   ModuleNotFoundError: No module named 'retrellysrag.engine.jobkinds'
   ImportError while importing test module '.../tests/storage/test_lease_start_checks.py'.
   E   ModuleNotFoundError: No module named 'retrellysrag.engine.jobkinds'
   2 errors in 0.12s
   ```

   Because that red is an import error, the M0 behaviour was also probed directly (a script
   in the scratchpad, `redprobe/probe_collect_tmp.py`, run against HEAD's `Maintenance` and
   against the working tree): two 48-hour-old files, `tmp/purge-<hash>-<id>.tmp` and
   `vectors/<fp>.2.vec.1-0a1b2c3d.tmp`, then `collect_tmp(apply=True)`:

   ```
   HEAD:          purge file survives: False | vec tmp survives: False   (exit 1)
   working tree:  purge file survives: True | vec tmp survives: True     (exit 0)
   ```

   So M0's `collect_tmp` deletes a day-old `purge-` file, the defect R11-N1 names and
   `test_moved_original_restored_after_a_day` step (1) checks. The worktree was removed.
3. The four worker-dependent tests fail in the real tree today (section above); with the patch
   in a scratch copy they pass. That is their red-before / green-after pair for the patch.
4. Fixes made to the tests while bringing them up, not to the code under test: test helper
   errors (a nested checkpoint spy, `wait_for` needs `what=`, gaps made by burning seqs because
   a superseded version keeps its chunks), and one expectation (scores, deviation 5).

## Deviations and assumptions

1. **`worker.py` not changed** (dispatch constraint). Plan text: "Three small changes sit in
   `storage/worker.py` ... the call that installs the hooks ..., the runner's
   `run_due_os_lock_hooks` calls before each claim and after each checkpoint ..., and the
   claim's kinds". Ready as a patch; 4 tests wait for it.
2. **Unit keys carry a round number** (`r<n>:start`, `r<n>:<first id>`, `r<n>:swap`). Plan:
   "units keyed by its range's first id"; RR-7: "deletes the job's own `job_checkpoints` rows
   in the same transaction and runs the first unit instead". `JobContext.checkpoint` inserts
   the unit's own key after its `apply`, so after a start-over the old key would be marked
   done and that range skipped in the new round; the round prefix keeps the rounds apart. The
   start-over transaction also inserts `r<n+1>:start` as done, so a resumed job knows its
   round.
3. **A unit also starts over when `covered_upto` is not the value the unit follows** (not only
   when the row is missing). Spec STO-283 names only the missing row. A mismatch cannot happen
   with one job at a time; the check is defensive.
4. **The swap checks `txn.epoch` itself.** Plan test: "a swap patched to skip `bump_epoch`
   raises `RuntimeError` and leaves the old tables". `DROP TABLE` and `ALTER TABLE ... RENAME`
   on FTS5 tables are not DML, so the store's visible-change guard does not see them; the swap
   raises the guard's own `RuntimeError("visible change without epoch raise")` when no raise
   happened.
5. **bm25 statistics after a rebuild.** In `test_rebuild_keyword_index_job` the results are
   the same ids in the same order, and scores agree to 1e-3 relative, not 1e-6. Probe: after
   one row of the contentless-delete `chunk_fts` is replaced (delete then insert, as a new
   context prefix does), FTS5's averages record (`chunk_fts_data` id 1) still counts the
   deleted row; the rebuilt table's record is exact. The per-row `docsize` rows are identical.
   So live replacements drift bm25 slightly until a rebuild. In
   `test_rebuild_derived_gives_same_results` (no replacements) scores agree to 1e-6 as the plan
   asks. See open point 1.
6. **`collect_orphans` deletes chunks with no placement row at all.** Plan and STO-282:
   "chunks with no placement in a retained version". A chunk row cannot be deleted while a
   placement row references it (foreign key), and expiry deletes an expired version's
   placements (DAT-077), so the two sets are the same in practice; the estimate counts with
   the check's definition.
7. **`collect_orphans` collects only the corpus's own temporary files**, not the data home's
   `tmp/` or other corpora's: it is a per-corpus job and M0's `collect_tmp` at every lease
   start covers the rest. Plan: "`collect_tmp` (which skips ...)".
8. **Originals objects are decided inside a fenced write transaction** before their deletion,
   so no `originals` row can commit between the check and the delete.
9. **The corpus's `index.lexical`** is read from its `corpus_settings` row
   (`tiers.switches."index.lexical"`, a JSON boolean) and is on without it. The switch keys are
   not registered before P3 (R3-F5 says P3 derives switches from the tier); a T1 corpus has the
   lexical switch on.
10. **`engine/jobkinds.py` holds one builder** besides the imports. Plan: "imports the
    handlers; no other logic". Task 20's `history_unsearchable_handler` takes a
    `CommitContext` builder, so `_commit_context` reads the corpus's history settings (user
    layer plus corpus layer), its switches and its active space.
11. **`check_corpus` stale ids reads the vector file with two private helpers of `vecfile`**
    (`_all_spaces`, `_read_on_disk`, marked `noqa: SLF001`) rather than parse the header again.
    `moved_original_pending` is a finding (not information), so a report is not ok while a
    moved object waits; `stale_ids_awaiting_lock` is information (`INFO_FINDINGS`).
12. **`enqueue_keyword_rebuild(store, queue)` does not use `queue`**: the pending check and the
    insert must share one transaction, which `SqliteJobQueue.enqueue` cannot join. The same for
    the other two helpers.
13. **The locked-original retry count**: the deletion is tried 6 times with 5 sleeps (one try
    and 5 retries, STO-140 "retried up to 5 times"); the plan's test sentence says "tried 5
    times with sleeps". `originals.py` counts the same way.
14. **`test_moved_original_restored_after_a_day`** uses a fake `time` module for
    `maintenance.collect_tmp` only, as the plan says, and part (3) uses a third corpus with the
    same killed-holder state.
15. **Extra tests beyond the plan list**: trigram-off drop, swap-without-raise, round trip,
    batch of 0, `collect_orphans` fence and job, vector publish path, history production kind,
    the worker registration test.

## Open points

1. bm25 drift from replaced rows in `chunk_fts` (deviation 5): FTS5's contentless-delete table
   keeps its averages record off by the replaced rows until a rebuild. Ranking stayed the same
   in the test, but scores move. For the end-of-P1 spec clarification, or P4 (keyword leg).
2. Without the worker patch, a holder without `worker.lock` spins claiming and requeuing a
   queued `rebuild_vector_file` every tick (observed 243 claims in 3 s). The patch must land
   before this code runs outside tests.
3. `collect_orphans` deletes `embeddings` rows that a vector file still lists; the next
   `vector_file_checks` (with `worker.lock`) tombstones them as stale ids (STO-115). Correct, but
   between the two, `check_corpus` reports those ids.
4. Task 23's open point on an idle store holding a directory open on Windows is not touched
   here.

## Test results

| Command | Result |
|---|---|
| `uv run pytest` (real tree, 3.13) | exit 1: 1697 passed, 6 failed, 3 deselected (608 s). The 6: my 4 patch-dependent tests (listed above), and `tests/_review_r7fb10c/test_probe.py::test_probe_two_busy_jobs_with_work_before_the_busy_wait` and `::test_probe_three_unequal_busy_jobs_go_idle`, which are another agent's review probes of the FB-10 worker work, not mine (that directory was gone by the 3.12 run) |
| `uv run --isolated --python 3.12 pytest` (real tree) | exit 1: 1698 passed, 4 failed (my 4 patch-dependent tests), 3 deselected (582 s) |
| `uv run ruff check` | exit 0, all checks passed |
| `uv run ruff format --check` | exit 0, 247 files already formatted |
| Scratch copy of the tree with the patch, 3.13, whole suite (project venv, `PYTHONPATH` on the copy) | 1700 passed, 0 failed, 3 deselected (565 s; the copy predates `test_keyword_rebuild_batch_of_zero_counts_as_one`, which passes in the real tree) |
| Scratch copy with the patch, `uv run --isolated --python 3.12 pytest tests/storage/test_rebuild.py tests/storage/test_lease_start_checks.py` | 34 passed |
| Real tree, `uv run pytest tests/storage/test_protocols.py tests/storage/test_maintenance.py tests/storage/test_originals.py tests/storage/test_purge_superseded_holder.py tests/storage/test_rebuild.py -k "not wait_for_the_lock"` | 187 passed |

Not run: Windows and Linux (CI). The Windows branches (a held file for the sharing error in
`test_collect_orphans_keeps_a_locked_original` and `test_hook_errors`; the `hold` child of
`test_checks_wait_for_the_os_lock`) have not run anywhere yet. No platform skip was added.

## Exact list of files changed

- `src/retrellysrag/storage/rebuild.py` (new)
- `src/retrellysrag/engine/jobkinds.py` (new)
- `src/retrellysrag/storage/maintenance.py`
- `src/retrellysrag/storage/protocols.py`
- `tests/storage/test_rebuild.py` (new)
- `tests/storage/test_lease_start_checks.py` (new)
- `tests/support/rebuild_child.py` (new)
- `tests/storage/test_protocols.py`
- `docs/plans/reports/m1-p1-task-21.md` (new, this report)
- `docs/plans/reports/m1-p1-task-21-worker.patch` (new, not applied)

Nothing committed. Scratch worktree at HEAD used for the red run was removed; the scratch tree
copies are in the session scratchpad only.
