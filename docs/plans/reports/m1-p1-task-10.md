# M1 P1 Task 10 report: epoch guard through triggers and cascades, the WAL-checkpoint method, the worker's busy rule

Plan: `docs/plans/2026-11-29-m1-p1-storage-core.md`, Task 10. Not committed (the
coordinator commits).

## Files

| File | Change |
|---|---|
| `src/retrellysrag/storage/corpus.py` | `_virtual_table`, `_WriteWatch` (the authorizer guard), `WriteTxn` takes the watch and applies rules (a) and (b), `SqliteCorpusStore._watch` made at open for a write store, `SqliteCorpusStore.wal_checkpoint` |
| `src/retrellysrag/storage/worker.py` | `_wal_checkpoint` now calls `store.wal_checkpoint` (no `_connection`); busy rule in `_run`; open-failure handling (`_OpenFailure`, `_reopen`, `_count_open_failure`, `_settle_open_failure`, `_Corpus.open_failure`, a step in `_step`, `_on_release`, `_lost`, `_halt`) |
| `tests/storage/test_epoch_guard_m1.py` | new, 13 tests |

No other file was changed. No existing test had to change.

## Requirements covered by passing tests

| Requirement | Tests |
|---|---|
| STO-345 | `test_trigger_write_to_visible_table_needs_epoch__STO_345`, `test_cascade_into_visible_table_needs_epoch__STO_345`, `test_cached_statement_still_sees_its_trigger__STO_345`, `test_trigger_that_changes_no_visible_row_is_not_a_change__STO_345`, `test_authorizer_failure_only_over_reports__STO_345`, `test_rebuild_tables_are_not_visible__STO_345__STO_283`, `test_every_schema_trigger_and_cascade_into_the_set_is_seen__STO_345` |
| STO-231 (R-54) | `test_store_wal_checkpoint_method__STO_231` |
| STO-055 (worker busy rule) | `test_busy_handler_error_requeues_the_job__STO_055`, `test_corrupt_handler_error_still_halts__STO_055` |
| STO-341, STO-166 (M1 part) | `test_open_failure_ends_the_job_at_the_crash_limit__STO_341__STO_166`, `test_failed_reopen_keeps_the_job_running__STO_341`, `test_open_failure_unsettled_at_release_leaves_the_job_running__STO_341__STO_166` |

## Red run (step 1)

The final test file run on `HEAD` (4f22205, which has Tasks 4, 7, 16) in a scratch worktree
(`git worktree add --detach`, removed afterwards):

```
E           Failed: DID NOT RAISE RuntimeError            (trigger, cascade, cached statement)
E           AttributeError: ... has no attribute '_virtual_table'   (authorizer failure test)
E       AttributeError: module 'retrellysrag.storage.corpus' has no attribute '_virtual_table'
E               AttributeError: 'SqliteCorpusStore' object has no attribute '_watch'
E       AttributeError: 'SqliteCorpusStore' object has no attribute 'wal_checkpoint'
E       AssertionError: assert 'failed' == 'succeeded'     (busy: M0 fails the job)
E       assert [0] == [0, 1, 2]                            (open failure: M0 fails at once)
E       AssertionError: assert [] == ['running', 'running']
E       AssertionError: assert ('failed', 0) == ('running', 0)
FAILED tests/storage/test_epoch_guard_m1.py::test_trigger_write_to_visible_table_needs_epoch__STO_345
FAILED tests/storage/test_epoch_guard_m1.py::test_cascade_into_visible_table_needs_epoch__STO_345
FAILED tests/storage/test_epoch_guard_m1.py::test_cached_statement_still_sees_its_trigger__STO_345
FAILED tests/storage/test_epoch_guard_m1.py::test_authorizer_failure_only_over_reports__STO_345
FAILED tests/storage/test_epoch_guard_m1.py::test_rebuild_tables_are_not_visible__STO_345__STO_283
FAILED tests/storage/test_epoch_guard_m1.py::test_every_schema_trigger_and_cascade_into_the_set_is_seen__STO_345
FAILED tests/storage/test_epoch_guard_m1.py::test_store_wal_checkpoint_method__STO_231
FAILED tests/storage/test_epoch_guard_m1.py::test_busy_handler_error_requeues_the_job__STO_055
FAILED tests/storage/test_epoch_guard_m1.py::test_open_failure_ends_the_job_at_the_crash_limit__STO_341__STO_166
FAILED tests/storage/test_epoch_guard_m1.py::test_failed_reopen_keeps_the_job_running__STO_341
FAILED tests/storage/test_epoch_guard_m1.py::test_open_failure_unsettled_at_release_leaves_the_job_running__STO_341__STO_166
11 failed, 2 passed
```

The two that pass on HEAD are regression guards that M0 behaviour is kept:
`test_trigger_that_changes_no_visible_row_is_not_a_change__STO_345` (plan: "M0 behaviour
kept") and `test_corrupt_handler_error_still_halts__STO_055` (plan: "still halts ... as in
M0").

## Commands and results

| Command | Result |
|---|---|
| `timeout 600 uv run pytest tests/storage/test_epoch_guard_m1.py -q` | 13 passed, exit 0 |
| `timeout 1200 uv run pytest tests/storage tests/tiers -q` (3.13, shared tree) | 690 passed, 1 deselected, exit 0 |
| `uv run --isolated --python 3.12 pytest tests/storage tests/tiers -q` (shared tree) | exit 2: collection error in `tests/storage/test_vecfile.py` (Task 18, in progress; not my file) |
| The same 3.12 run in a scratch worktree at HEAD 4f22205 with only my three files copied in | 681 passed, 1 deselected, exit 0 (the difference from 690 is other agents' uncommitted tests) |
| `uv run ruff check` (my three files, shared tree and scratch worktree) | All checks passed, exit 0 |
| `uv run ruff check` (whole tree) | exit 1: 12 E501 errors, all in `tests/storage/test_vecfile.py` and `tests/support/vec_writer.py` (Task 18's files) |
| `uv run ruff format` / `--check` (my three files) | 1 file reformatted, then `--check`: 3 files already formatted, exit 0 |

`tests/ingest` does not exist yet (Task 20), so the plan's step 4 command ran on
`tests/storage tests/tiers`. Other agents work in the tree (FB-9: `originals.py` and its
tests were modified while I worked), so I ran my directories only.

## How it works

**Guard (STO-345).** A write store gets one `_WriteWatch` at open (in `__init__`, after the
migrator has run). Its authorizer never denies and records the lower-cased name of every
table an insert, update or delete is authorized for, plus `_virtual_table(name)`. Before a
statement text not yet seen on this connection the authorizer is installed again (expiring
cached statements); after the run the found set is stored per text, replaced whenever a
re-prepare reports again. A statement is a visible change when (a) a visible table its text
names and `total_changes` moved, or (b) a visible table only the authorizer found and
`total_changes` moved by more than the statement's own rows (`rowcount` for `execute`, rows
returned for `query`).

**Worker.** Handler errors: `STO_DB_BUSY` = retry (`_Leave(job, "requeue")`, one warning
naming job and code); `STO_DB_BUSY` with `detail.reason = open_failed` = a failed attempt
(job stays `running`, one warning; next tick the runner opens the corpus store again; on
success the new store replaces the old one and `requeue_after_open_failure` is called);
`STO_DISK_FULL` pause; `STO_DB_CORRUPT` halt; `LeaseLost` stop; other fail (M0, unchanged).
While the open failure is not counted, nothing new is claimed on that corpus (as with M0's
pending job change) and a yield is still honoured.

Error classes at the new boundaries, each tested except where noted:

| Boundary | Error | Class |
|---|---|---|
| Authorizer callback | any exception | over-report: the statement reaches every visible table (tested) |
| Write without `bump_epoch` | visible change | `RuntimeError`, rolled back (tested) |
| Re-open after an open failure | open fails (`RagError`, `OSError`) | retry next tick, job `running`, warning per failed open (tested) |
| Re-open after an open failure | `STO_DB_CORRUPT` | halt (not tested) |
| `requeue_after_open_failure` | `LeaseLost` | stop; `_lost` gives the lease up, the successor's recovery counts the job (not tested) |
| `requeue_after_open_failure` | `STO_DB_CORRUPT` | halt (not tested) |
| `requeue_after_open_failure` | other storage error | retry next tick, warning (not tested) |
| Release with the failure uncounted | open fails or write fails | job left `running`, not requeued (tested for a failed open) |

## Deviations and assumptions

1. **Rule (a) uses `total_changes` movement, not `rowcount > 0`.** Plan: "(a) a table its
   text names is visible and it changed rows itself (`rowcount > 0`; for `query` ... any
   `total_changes` movement)". I kept M0's rule (`total_changes` moved) for `execute` too.
   It is strictly more conservative: it also catches a `BEFORE` trigger that writes the same
   visible table the text names while the row itself is skipped (`RAISE(IGNORE)`), which the
   `rowcount` rule would miss, since rule (b) only looks at tables the text does not name. It
   never lets through something the plan's rule refuses.
2. **The authorizer adds both the raw name and `_virtual_table(name)`.** Plan: shadow tables
   are "mapped to its virtual table". Keeping the raw name as well can only over-report (a
   visible table whose own name ended in an FTS5 suffix would otherwise be lost). No visible
   table has such a name today.
3. **The per-connection text map is capped** at 4096 entries `[CAL]` and cleared when full.
   Plan does not mention a cap; the map would otherwise grow with every dynamic text (for
   example `IN (?,?,...)` lists). A cleared text counts as unseen, so its next run re-installs
   the authorizer and reports again: no loss of detection.
4. **The callback catches `BaseException`**, per the plan's "catches everything".
5. **`worker._wal_checkpoint` stays as a one-line wrapper** over `store.wal_checkpoint`.
   Plan: "move `_wal_checkpoint` into the store ... `worker.py` calls it and no longer touches
   `store._connection()`". Five tests in `tests/storage/test_worker.py` monkeypatch
   `worker._wal_checkpoint` to watch checkpoints; keeping the name kept them unchanged. The
   `ast` scan confirms no `_connection` attribute in `worker.py`.
6. **Where the unit's subject comes from (assumption, needs the coordinator's eye).** Plan:
   `requeue_after_open_failure(..., subject_kind=..., subject=...)` without saying where the
   runner gets them; the runner does not know a handler's unit. I read them from the error's
   `detail` (`subject_kind`, `subject`, both strings, else neither): the handler that knows
   its unit adds them before letting the error propagate. Task 7's `_open_failed` sets only
   `reason`, so a handler that adds nothing gets the requeue and the crash count without a
   dead letter. Later handlers (Tasks 19 to 21) must add the keys for STO-341's dead letter.
7. **"Next successful open" is a fresh `SqliteCorpusStore.open(record, "write")`**, which
   replaces the runner's store and queue for that corpus on success. Spec STO-341: "at its
   next successful open, in a fenced write ...". Reading it as the runner's existing
   connection would count the failure at once, without any open; I chose the literal
   reading. The lease hooks look the store up through `self.corpora`, so they use the new one.
8. **A failed open is an idle tick.** While the failure is uncounted the step returns "no job
   ran", as M0's pending job change does, so `idle_exit_s` can end the loop; the release
   then tries once more and otherwise leaves the job `running`. One test uses
   `idle_exit_s=10` for that reason.
9. **Test-only access to private names:** `corpus._virtual_table` (named by the plan),
   `store._watch.reach(sql)` (the schema-scan test), and `storage.sqlite._open_failed` (to
   build Task 7's exact error).
10. **Schema-scan test plants paths.** The M1 schema's triggers only `RAISE` and it has no
    foreign-key actions, so the scan has nothing to check by itself. The test plants one
    trigger (`dead_letters` to `sources`) and one cascade (`t_parent` to `chunks`) and asserts
    the scan finds them, so it cannot pass vacuously; it then checks every path found.
11. **Run on `tests/storage tests/tiers`**, not `tests/ingest` (does not exist yet).

## Known limits (not fixed, for the reviewer)

- A test or tool that calls `conn.set_authorizer(None)` on the store's write connection
  (`tests/storage/test_embeddings.py::test_coverage_and_wanting__STO_105` does so inside a
  read transaction) removes the watch's authorizer until the next unseen text re-installs
  it. Texts already in the map keep their recorded tables, so only a trigger added later and
  seen only by such a text would be missed. Production code has no other authorizer.
- The authorizer also runs (cheaply) during prepares of read transactions on a write store;
  the guard logic itself does not run there.
- A handler raising `STO_DB_BUSY` every run is requeued forever (the spec's retry class).
  The loop then never goes idle. That is STO-055's class as the plan states.
- Task 21's three seams are unchanged: the `on_acquire.extend` line, the place before each
  claim (no `run_due_os_lock_hooks` call yet) and the claim's `kinds`.
