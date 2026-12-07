# Plan re-review: fixes to the M1 phase map and P1 plan

| | |
|---|---|
| Documents | `docs/plans/2026-11-29-m1-p1-storage-core.md`; `docs/plans/2026-11-29-m1-phases.md` (as at `ccda89b`) |
| First review | `docs/plans/reviews/m1-p1-plan-review.md` (PR-1 to PR-27 and the coordinator's audit) |
| Reviewer | `plan-reviewer`, 2026-11-29 |
| Scope | Only the fixes (`git diff 4c86c5d ccda89b -- docs/plans/`), in the order of weight the coordinator gave: PR-4, PR-6, PR-5, PR-11, the phase-map moves, and new inconsistencies |
| Commands and probes | A scratch script checked section 4 of the phase map against `spec_check.milestone_ids` (1,009 M1 IDs, each in exactly one row, every row count right; P1 90, P2 179, P3 236, P4 167, P5 167, P6 157, P7 13). A second script checked the 90 requirement-map rows against their tasks' text (every test named in its task, its ID in its name, no backticks). An in-memory FTS5 probe on SQLite 3.53.1 (Python 3.13, the project venv) checked how an external-content trigram table answers a rowid lookup and a `delete` of a row it does not hold |

| Severity | Count |
|---|---|
| must-fix | 1 |
| should-fix | 9 |
| note | 4 |

## Findings

### PR2-1 (must-fix) Choice 2, Task 18: a rebuild's `.tmp` file is written without the lock, and a successor uses the same name

| | |
|---|---|
| Where | Choices row 2; Task 18, "The write lock and the re-check" ("writing the private `.tmp` file of a rebuild needs no lock (no reader or successor references it), its rename does") and "`rebuild`" |
| Evidence | STO-113 fixes the name: "allocate `<fp>.<g+1>.vec.tmp` in `vectors/`". A successor computes the same `g+1` from the same `file_generation` when the stalled holder's swap never happened. Take this case. Holder A is in a `rebuild` (a long job, so the likeliest place for a stall) and is writing batches into `<fp>.<g+1>.vec.tmp`. A stalls; B takes over without the lock. A resumes: its heartbeat finds zero rows and frees `worker.lock` (the release hook waits only for a mutation step, and `.tmp` batches are not steps). A's runner thread keeps writing batches, because nothing re-checks between batches. B's heartbeat takes the lock, `vector_file_checks` runs `sweep_leftovers`, which deletes `*.vec.tmp`. On Windows that delete fails while A holds the file open (a sharing error, so it is kept), and B's own `rebuild` later opens the same path. Python's `open` on Windows shares read and write access, so both processes now write one file. A's batches use A's layout (its capacity, its row count) and land inside B's file. The header's `static_crc32` covers bytes 0 to 75 only, so B renames and publishes a file whose header is valid but whose rows are wrong. Exact search stops being exact without any notice: a row whose file value is wrong is never taken as a candidate, and the repeat rule of step 5 trusts the file scores (STO-121). On POSIX the same happens if A opens the `.tmp` by path more than once. Either way, A's error clean-up ("the `.tmp` file is removed") can delete B's `.tmp` by name. STO-343: "do not … overwrite or append to a file a successor references" |
| Fix | Make each batch write into the `.tmp` file a mutation step (`fence_check`, `write_lock`, the `os_lock_held` re-check, the write). On a false re-check, stop, close the one handle, and leave the file to the lock holder's sweep. Also make the `.tmp` removal on error a step with the re-check. Write the `.tmp` through one handle opened once. When B's `rebuild` finds an existing `.tmp` it cannot remove (a Windows sharing error), it defers as the no-lock case does and does not open that file. Add a test. A child stops between two `.tmp` batches (a seam). It is suspended, B takes over, then the child is killed or resumed, and B gets the lock and rebuilds. Assert that the child writes no byte after `os_lock_held` turns false (the file's digest is stable, or a write spy) and that B's file equals the brute-force rows. On Windows, assert also that B defers while the child's handle is open. Alternative: per-attempt unique `.tmp` names, which needs a Task 1 row amending STO-113's name (`sweep_leftovers` already removes any `*.vec.tmp`) |

### PR2-2 (should-fix) Task 18, tests (c) and (d): the race test contradicts the step order, and the real-writer test does not assert the wait

| | |
|---|---|
| Where | Task 18 Step 1, `test_lock_not_freed_during_a_file_write__STO_343` (d) and `test_resumed_lock_owner_append_leaves_file_correct__STO_343` (c) |
| Evidence | (d) says "A's runner calling `publish` meanwhile blocks on the write lock … A's `publish` then takes the write lock, re-checks, finds `os_lock_held` False and writes nothing". The step order is "`store.fence_check(lease)` (STO-197, STO-198, outside the lock); take `write_lock`; re-check". By then `_mark_lost` has set `held.lost` (M0 sets it before `_drop`), so `_verify` returns False and `fence_check` raises `LeaseLost` before the write lock is reached. A correct implementation fails this assertion. (d)'s core, a stand-in writer inside the write lock and `lock_proc` kept out until it returns, does exercise the hook. But no test shows that a real `publish` step holds the lock long enough to stop the free. (c) has that set-up: A is blocked in `_before_file_write`, inside the write lock, and once resumed its heartbeat drops the lease while A is still blocked. But (c) sends `go` at once and asserts nothing about the lock in between |
| Fix | In (d), either assert that the runner's `publish` raises `LeaseLost` (with the file's SHA-256 unchanged), or start `publish` before the row move, with a seam between `fence_check` and `write_lock`, so that it really waits on the lock. In (c), after resuming A, wait until A has lost the lease (its log line, or `lost?` through the child). Then assert that a `lock_proc` child polled for `3 * heartbeat_s` cannot take `worker.lock`. Then send `go`, and see the child take the lock once A reports `appended` |

### PR2-3 (should-fix) Task 8: the hook thread can join itself when it gives the lease up

| | |
|---|---|
| Where | Task 8, "Release and `_drop` wait for a running hook thread (with the heartbeat's join timeout) before freeing the lock"; Task 21's `on_os_lock` hook |
| Evidence | The `os-lock-hooks` thread runs `vector_file_checks`, whose `fence_check` and fenced writes reach `_verify`, which calls `_mark_lost` on a lost hold, and `_lost_any`, which does the same on a fence refusal. `_mark_lost` takes the mutex without waiting and, if free, runs `_drop` on that same thread. `_drop` then joins the running hook thread, which is the current thread: `Thread.join` raises `RuntimeError`. `held.dropped` is already true at that point (M0 sets it first), so nothing ever frees `worker.lock`. The process keeps the operating-system lock for a lease it lost, and the successor never writes vector files until that process exits. M0 guards this for the heartbeat thread (`thread is not threading.current_thread()` in `_release_held`). The plan does not say the same for the hook thread |
| Fix | State that `release` and `_drop` skip the join when called on the hook thread itself, as M0 does for the heartbeat thread. Add a case to `test_file_write_functions_follow_the_hook_outcome__STO_343`: a hook thread whose fenced write is refused gives the lease up, and a `lock_proc` child then takes `worker.lock` |

### PR2-4 (should-fix) Task 21: a unit's read must be in its write transaction

| | |
|---|---|
| Where | Task 21, `rebuild_keyword_index` ("Each unit reads the current state of its id range … and writes its rows …, then raises `covered_upto` … in its checkpoint's transaction") |
| Evidence | The dual-write rule is correct only if a unit's read, its writes and its `covered_upto` raise are one write transaction, so that each content commit falls either before the unit (the read sees it) or after it (the commit sees the raised `covered_upto` and writes twice). The sentence can be read as "read, then write and raise in the checkpoint". If the read runs in an earlier read transaction, a supersession that commits in between is lost. The chunk is unindexed, `index_changes` does not write twice because the id is still above `covered_upto`, and the unit then writes the chunk's stale row into `chunk_fts_new`. This breaks STO-093 after the swap. The between-units test stops the job only between units, so it would pass either way |
| Fix | Say that the unit's read runs inside its checkpoint's write transaction (`BEGIN IMMEDIATE`). Add a seam inside a unit, after its read: a commit attempted there must wait for the unit's transaction to end (single writer) and then dual-write |

### PR2-5 (should-fix) Tasks 16 and 19: how `add` and `remove` know a trigram row exists

| | |
|---|---|
| Where | Task 16 ("`add` of an id that already has a row replaces it (delete, insert)"; "`remove` of an id with no row changes nothing"); Task 19 step 5 ("The remove side runs whatever `ctx.lexical`") |
| Evidence | Probe (SQLite 3.53.1): on an external-content trigram table over `chunks`, `SELECT rowid FROM trg WHERE rowid = 2` returns 2 for a chunk that has no trigram row, because the lookup reads the content table. The contentless table answers truthfully (`[]`). If the existence check goes through `chunk_trgm` or `chunk_trgm_new`, every `add` and `remove` issues the FTS5 `delete` for rows that do not exist. The dual writes make this routine: a covered id whose chunk was unindexed when its unit ran and is indexed later, and removes "whatever `ctx.lexical`" for chunks added while lexical was off. FTS5's documentation calls a `delete` with values that do not match the stored row a corruption. In the probe it did not change `LIKE` results for an absent rowid (`detail = none`), but no plan test would see it if it did. FTS5's `integrity-check` with rank 1 does not help, because `chunks` holds unindexed rows by design |
| Fix | In Task 16, state the source of truth: a chunk id has a trigram row exactly when it has a `chunk_fts` (or `chunk_fts_new`) row, both being written together, or read `<table>_docsize`. Issue the trigram `delete` only then. Add to `test_rows_follow_add_and_remove__STO_093` and to `test_rebuild_table_writes_follow_the_rebuild_row__STO_283`, with trigram on: a `remove` of an id that has no row, then the ids of `chunk_trgm_docsize` (or `chunk_trgm_new_docsize`) equal the expected set. Assert the same docsize set in Task 21's between-units test after the swap |

### PR2-6 (should-fix) Task 21: the rebuild's artifact unit names `context_prefix` artifacts

| | |
|---|---|
| Where | Task 21: "then the `valid` indexable and `context_prefix` artifacts up to theirs"; the estimate rule ("indexed chunks plus `valid` indexable and `context_prefix` artifacts") and `test_keyword_options_change_enqueues_one_rebuild__STO_097`'s estimate |
| Evidence | A `context_prefix` artifact has no keyword row of its own (`INDEXABLE_ARTIFACT_KINDS` is `table_summary` and `figure_description`; Task 19 step 3 skips other kinds). A prefix is a field of its chunk's row. If the artifact unit writes a row for each `context_prefix` artifact, the swapped table holds rows the live index never has. `test_keyword_rebuild_keeps_changes_between_units` ("equals the indexed chunks plus the valid indexable artifacts, exactly") would then fail, so the text and the test disagree |
| Fix | Say that the artifact unit writes rows for valid `table_summary` and `figure_description` artifacts only, and that chunk units read `context_prefix` artifacts for the prefix field. Count the estimate the same way, or say why the prefixes are counted |

### PR2-7 (should-fix) The DDL of `chunk_fts_new` and `chunk_trgm_new` is produced after the tasks that use it

| | |
|---|---|
| Where | Task 10 `test_rebuild_tables_are_not_visible__STO_345__STO_283` (wave 4), Task 16 `test_rebuild_table_writes_follow_the_rebuild_row__STO_283` (wave 2), Task 19 `test_dual_writes_while_keyword_rebuild_runs__STO_283` (wave 4): each creates the tables "as Task 21 creates them"; Task 21 (wave 6) owns the creation |
| Evidence | No task before wave 6 produces the statement. Three implementers would each write their own DDL, which can differ from Task 21's: `content = 'chunks'`, the column name `text`, `detail = none`, and the `tokenchars` of `chunk_fts`. Task 16's `table="rebuild"` writes depend on that DDL |
| Fix | Give Task 16 (`storage/keyword.py`) `create_rebuild_tables(txn, options: KeywordOptions)`, which drops any leftover tables and creates both. Tasks 10, 16 and 19 call it in their tests, and Task 21's first unit calls it |

### PR2-8 (should-fix) Tasks 21 and 22: error classes and races of `recover_moved`

| | |
|---|---|
| Where | Task 21, "Acquire checks on `on_acquire`" (`recover_moved` at the front) and the hook error rows; Task 22 steps 4 to 6 |
| Evidence | (a) M0's rule for `on_acquire`: "A hook that raises gives the lease back and re-raises". Task 21 classifies only `STO_DB_BUSY`, `LeaseLost` and `STO_DB_CORRUPT`. A move back that fails with a sharing error (Windows, a scanner holding the `purge-` file) or another `OSError` would therefore give the lease back at every acquire, and the corpus would never be held. (b) After a takeover, B's `recover_moved` at acquire can put the object back while the stalled A is between its move and its refused transaction. A's step 5 then finds its moved file gone, and the plan does not say that this is fine. The same applies to step 4's delete after B has already deleted the file. (c) `collect_orphans` without a lease cannot run the fenced `recover_moved`, and the plan does not say it is skipped |
| Fix | (a) `recover_moved` applies STO-140's file retry rule per file. A file that still fails is logged at warning, left in place, reported by `check_corpus`, and does not raise. Only `LeaseLost` and `STO_DB_CORRUPT` propagate. (b) Steps 4 and 5 treat a missing moved file as done (`missing_ok`). (c) Say that `collect_orphans` without `lease` skips `recover_moved`. Add (a) to `test_hook_errors__STO_288` |

### PR2-9 (should-fix) Phase map section 5.2: the PLG row names one phase for IDs in three

| | |
|---|---|
| Where | Section 5.2, row "PLG-215 to PLG-267 (PLG-265 `budget`, `duplicates`) / Commands of later milestones / P6" |
| Evidence | The M1 IDs of spec 16's `PLG 215 267 M1 … (parts)` row are PLG-260 to PLG-267. Section 4 places PLG-260, PLG-261 and PLG-267 in P3, PLG-264 to PLG-266 in P5, and PLG-262 and PLG-263 in P6. Only PLG-265 is named with a clause. A P3 or P5 plan reading the table would not know that it must mark the later parts of `approve`, `profile` or `doctor` |
| Fix | Split the row by phase, and give the later clause of each ID (or say "none beyond PLG-265's `budget` and `duplicates`") |

### PR2-10 (should-fix) Phase map section 5.1: clauses the PR-8 and PR-9 moves created are missing

| | |
|---|---|
| Where | Section 5.1; section 3, P2 and P3 content |
| Evidence | MOD-075 (now P2): "fixed when the corpus is created"; "whose default is that of the profile's default embedder". Section 3 says the derived default "arrives with P3's catalogue", and corpus creation as an operation is COR-010 (P3). OPS-094 (now P3): "It is not exported, not snapshotted" (export and snapshots are P5), and the sweep runs "at server start" (P6). The trace check will count MOD-075 and OPS-094 as covered by P2's and P3's tests alone |
| Fix | Add rows to 5.1: MOD-075 (P2), the profile-default clause and the creation through `corpus_create`, tested in P3; OPS-094 (P3), the export and snapshot exclusions, tested in P5, and the server-start sweep, tested in P6 |

### PR2-11 (note) Phase map: "three named P3 tasks" against two named waits

Section 1 says P2 depends on "three named P3 tasks (section 3, P2)". Section 3 names two P2
waits: `pick_embedder`, and the estimate of ING-290 through MOD-064 and MOD-066. It names no
P3 task, and leaves that to the plans. Write "the P3 tasks that deliver `pick_embedder`, timing
(MOD-064) and `estimate` (MOD-066)" in both places, or drop the number.

### PR2-12 (note) P1 plan, Review units: a leftover empty table

The section starts with a header row `| Unit | Tasks | Reviewer | Focus | Before |` and its
separator, followed by prose and then the real table. The first table is empty and renders as a
broken table. Delete it.

### PR2-13 (note) Choice 4 on Windows: writability of a directory

`os.access(dir, W_OK)` does not report a read-only directory on Windows. There the read-path
migration proceeds and fails later. If the failure is at the backup copy into
`migrations-backup/`, it is `STO_MIGRATION_FAILED` (class "halt (doctor)"), not
`STO_SCHEMA_TOO_NEW`, so every query of that corpus fails with a halt code. This case is rare.
When the read-path migration fails because the backup or journal cannot be created, Task 4
could map the failure to `STO_SCHEMA_TOO_NEW` (nothing changed, the source untouched).

### PR2-14 (note) Two small accuracy points

- Choice 2's reason says "a stalled holder that resumes writes only rows it committed while it
  held the lease". Suppose `publish` stalls after its `fence_check` and before its read
  transaction. It then reads every row above `high_water`, a successor's committed rows
  included, and appends them while it still holds `worker.lock`. This is harmless: the rows are
  committed, a later `publish` starts above the new `high_water`, and confirmation rescores from
  SQLite. But the sentence is not what the code guarantees. Reword it as "appends only
  committed rows, and only while it holds `worker.lock`".
- File ownership: "Files changed by more than one task" omits `storage/corpus.py` (Tasks 4 and
  10, waves 1 and 4). There is no conflict, but the list claims completeness.

## Checked and sound

- **PR-4 core.** The free order (mark the hold in the predicates' map, enter the
  `before_lock_release` hooks, free `worker.lock`, exit the hooks), together with a re-check of
  `os_lock_held` under the per-corpus write lock, closes the window for every mutation that is
  a step. A writer that took the lock before the mark finishes its step before the free. One
  that takes it after the mark writes nothing. I found no deadlock among the heartbeat thread,
  the runner and the hook thread. Steps call nothing in the lease but `os_lock_held`, so the
  heartbeat thread can hold the `WorkerLease` mutex while it waits on the write lock without a
  cycle. The map's lock is not held across the hook. `release` on another thread waits on the
  mutex for at most one step. The heartbeat thread's other waits do not block (the mutex try,
  the lock try). Task 8's `test_before_lock_release_holds_the_lock_until_the_hook_exits`
  exercises the hook ordering for both `_drop` and `release`, and a hook that raises. (The
  exceptions are PR2-1, PR2-2 and PR2-3.)
- **PR-6 bounds.** `dual_write` (at or below `covered_upto`, or above the start bound of the
  id's own class, chunk or artifact) leaves no id written by both a unit and a dual write. It
  misses no id, provided PR2-4 holds. `covered_upto` stays below `2**62` through the chunk
  units, so pre-existing artifacts are left to the artifact unit, and after that unit it covers
  every chunk id. A reused `chunk_seq` at or below the start bound falls on one side or the
  other and is handled by that side. Every unit writes in a fenced checkpoint transaction, so a
  superseded holder's late unit is refused. Its job resumes from the checkpoint and
  `covered_upto` in one transaction. A failed or cancelled job leaves the row, dual writes keep
  the tables current, and the next job's first unit recreates them atomically. The new tables
  stay outside the visible set through the exact-suffix mapping of Task 10, and `corpus_meta`
  is not visible either, so units need no epoch raise. The swap is one fenced write.
- **PR-5.** `collect_tmp` skips `purge-` files whatever the corpus or age. `recover_moved`
  runs first at acquire and in `collect_orphans`, and `check_corpus` reports a pending file.
  The 25-hour fake-clock test covers another corpus's lease start, the corpus's own lease
  start and `collect_orphans`, and checks that ordinary `tmp/` files are still collected.
  Step 2 shows the test failing on M0.
- **PR-11.** No query-path open waits on `migrate.lock`. `open_for_write(wait=False)` takes
  only holds it can get and releases only those. A held lock gives the retryable `STO_DB_BUSY`
  with `detail.reason = migrating`, tested at under 2 s against a child process and against
  another thread. Writability is decided from the corpus file and directory, never from the
  registry, with a test on a read-only registry. The registry and query-log rows are
  consistent with STO-034 and STO-346. Task 11's `migrate=False` refuses every non-zero
  migration on the query path, and creating a version-0 log is owner question 4.
- **Phase map partition** (scratch script): 1,009 IDs, each once; every row count right; the
  section 4 totals match. MOD-075 in P2 and OPS-091 to OPS-094 and OPS-096 in P3 leave no
  earlier phase depending on a later one, except the clauses of PR2-10. OPS-090 and OPS-097
  (completeness over every action) correctly stay in P5. P2's waits on P3 are task-level and
  the phases may overlap.
- **Section 5.1** rows match the owner specs' clauses (DAT-280, DAT-074, DAT-144, DAT-164,
  DAT-073, STO-153, CFG-037, TIR-029, COR-040). **Section 5.2** matches spec 16 section 11's
  M1 `parts` rows except the PLG row (PR2-9). TIR-105 and QRY-040 are the only M1 IDs of their
  `parts` rows with a stated later clause.
- **Requirement map:** 90 rows, each test named in its task's Step 1 with its ID, no
  backticks. Renamed tests (PR-17's STO-257 tests and the new STO-343 tests) are in their rows
  where they are the row's test.
- **Waves and ownership:** no wave holds two tasks changing one file, and no task depends on a
  later wave (apart from PR2-7's DDL). Every review unit a later task builds on is named in
  that task's "Depends on" column. R10 groups 21 with 22, on which it depends, as one
  connected unit.

## Audit (coordinator, 2026-11-29)

All findings hold. The P1 plan's fixes were applied by the `general-purpose` agent that
applied the first round (Opus, high); the phase map's by the coordinator. A mechanical check
afterwards: the phase map partitions the 1,009 M1 IDs; the P1 requirement map has 90 rows equal
to the P1 IDs, each test named inside its own task; no wave holds two tasks changing one file.

| Finding | Outcome |
|---|---|
| PR2-1 | Fixed: each rebuild attempt writes its own `vectors/<fp>.<g+1>.vec.<lease generation>-<random>.tmp` through one handle, re-checks `os_lock_held` between batches, and renames or removes it as a locked step; the sweep removes any `*.vec.*.tmp` it can; Task 1 amends STO-113's names; Task 18 test (e) with a child stalled between batches |
| PR2-2 | Fixed: test (d) expects `LeaseLost` with the file unchanged; test (c) checks that `worker.lock` stays held while A's write step runs |
| PR2-3 | Fixed: the hook thread skips the self-join; test case added |
| PR2-4 | Fixed: a unit's read, writes and `covered_upto` raise share one write transaction; seam test |
| PR2-5 | Fixed: a trigram row exists exactly when the contentless keyword row does; the existence check reads the contentless table; docsize assertions |
| PR2-6 | Fixed: the artifact unit writes `table_summary` and `figure_description` rows only; prefixes are read into chunk rows |
| PR2-7 | Fixed: Task 16's `create_rebuild_tables`; Task 10 now depends on Task 16 (earlier wave) |
| PR2-8 | Fixed: `recover_moved` uses STO-140's retry rule and never gives the lease up for a file error; a missing moved file counts as done; `collect_orphans` without a lease skips it |
| PR2-9 | Fixed: section 5.2's PLG row split by phase |
| PR2-10 | Fixed: section 5.1 rows for MOD-075 (P3) and OPS-094 (P5, P6) |
| PR2-11 | Fixed: the P2 dependency names the P3 deliverables |
| PR2-12 | Fixed |
| PR2-13 | Fixed: a read-path migration that cannot create its backup or journal gives `STO_SCHEMA_TOO_NEW` |
| PR2-14 | Fixed: choice 2's reason reworded; `storage/corpus.py` listed among shared files |
