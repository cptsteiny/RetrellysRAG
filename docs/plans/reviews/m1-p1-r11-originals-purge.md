# M1 P1 review R11: originals purge and release (Task 22)

| | |
|---|---|
| Unit | R11 of `docs/plans/2026-11-29-m1-p1-storage-core.md`: Task 22, commit d8976a7 (`storage/originals.py`, `storage/protocols.py`, `tests/storage/test_purge_superseded_holder.py`, the patch to four M0 tests in `tests/storage/test_originals.py`) |
| Reviewer | `code-reviewer`, 2026-12-02 |
| Standard | Spec 02 STO-061, STO-140, STO-142, STO-143, STO-197, STO-198, STO-279, STO-282, STO-343; the plan's Task 22 steps 1 to 9 and error classes, choice 3, SR-7, SR-17, RR-9, RR-15; the implementer's report `docs/plans/reports/m1-p1-task-22.md` |
| Probes | `tests/_review_r11/test_probe_r11.py` (6 probes, macOS, Python 3.13), run against d8976a7 and against six single-line mutants of `originals.py` in a scratch worktree at d8976a7; probe directory and worktree deleted |
| Result | 0 must-fix, 3 should-fix, 4 notes |

Classes: **must-fix** = wrong behaviour, data loss, safety or a broken decision; **should-fix** =
a requirement not met or not really tested; **note** = a real but low-impact defect, or a point
for a later task.

No path was found in which an object that some version still holds as `stored` ends up deleted
(see "Checked and found sound"). The guards that prevent it are in the code, but several of
them have no test that would fail if they were removed (R11-F1).

## R11-F1 Five guards of choice 3 survive their removal: release's in-transaction re-read, the step-4 put-back, release's fence read, recover-first and the failed-move rule

| Field | Content |
|---|---|
| ID | R11-F1 |
| Class | should-fix (severity major) |
| Status | confirmed (mutants and probes) |
| Requirement | STO-143 (1) "reads the fence ... then it runs `recover_moved`", (2) "an object that cannot be moved keeps its file and its row and is reported as failed", Release "move and delete an object only when no version outside the named ones holds it as `stored`"; STO-197 "also reads the fence before it moves files aside"; STO-343; plan Task 22 behaviour 6 and 8; report section 7 row "`release`'s 'held by another version?' read, then the move" |
| Where | `src/retrellysrag/storage/originals.py:560` and `:566` (re-read inside the transaction), `:431` (step-4 put-back of an object still held), `:399` (release's `fence_check`), `:378` and `:400` (`_recover()` before the moves), `:557` (`rows[0][1] in failed`) |
| Scenario | Each mutant below is a plausible regression that the task's own tests (`test_purge_superseded_holder.py`, `test_originals.py`, `test_protocols.py`, 130 tests) all pass. M-a: `_release_rows` drops the in-transaction `_held_elsewhere` check (`free = digest in moved`, row deleted whenever moved). Then an in-process document commit that takes O as `stored` between release's move and its transaction (its `record` check ran before the move) ends with that version `stored`, O's `originals` row deleted and O's file deleted: **data loss of a referenced original**. M-b: step 4 does not put back an object whose row stayed: the same scenario leaves O in `tmp/` while a version holds it `stored`. M-c: `release` without its `fence_check`: a superseded holder's release moves files before any fence read. M-d: `purge` without `_recover()`: a crash-left `purge-` file of O makes the next purge find O missing, report `bytes_freed` 0 and write events with `bytes_freed` 0. M-e: `_release_rows` ignores `failed`: a version whose object could not be moved becomes `purged` with its file and row kept, so the expiry retry (DAT-077) never happens |
| Evidence | Scratch worktree at d8976a7, each mutant applied alone: M-a, M-b, M-c, M-d, M-e and "no recover in release": `130 passed` each. The report's mutant list (section 3) covers other guards but not these. Probes on the real code all pass, and each fails on its mutant: `test_probe_release_rereads_holders_in_txn` (M-a: `rows []`, `bytes_freed=8`, the new version `stored`; M-b: object missing at its path), `test_probe_release_fence_before_move` (M-c), `test_probe_purge_runs_recover_first` (M-d: `bytes_freed=0`), `test_probe_release_failed_move_keeps_version_stored` (M-e). The probes are kept at `/private/tmp/claude-<uid>/-Users-<user>-AIAgents-RetrellysRAG/a7e398b9-6c70-4c2d-8210-2315bb8c2608/scratchpad/test_probe_r11.py` for reuse |
| Suggested fix | Add four tests (the probes are a starting point): release with a version that becomes `stored` in the `_after_move` seam (row kept, file back at its path, no `purge-` file); release with the fence raised (`LeaseLost`, `_before_move` never reached); release with a move that fails (version stays `stored`, no event, `failed` set); purge with a crash-left `purge-` file of a stored object (`bytes_freed` is the size, events carry the size, no `purge-` file left). Run each against its mutant |

## R11-F2 `recover_moved` lets a raw `sqlite3.OperationalError` from the fence read escape; the test injects a `STO_DB_BUSY` that `fence_check` cannot raise

| Field | Content |
|---|---|
| ID | R11-F2 |
| Class | should-fix (severity minor) |
| Status | confirmed (probe) |
| Requirement | Plan Task 22 behaviour 6 ("Only `LeaseLost` (the fence) and `STO_DB_CORRUPT` propagate"); plan error-boundary row for the `recover_moved` hook (line 3998: "the hook does not raise, the lease is kept"); STO-143 ("never makes the holder give up the lease"); report section 8 row "`STO_DB_BUSY` at the fence read: warning, nothing touched, returns 0" |
| Where | `src/retrellysrag/storage/originals.py:610-616` (catches `RagError` only); `src/retrellysrag/storage/corpus.py:486-497` (`fence_check` reads through `read_txn`); `src/retrellysrag/storage/sqlite.py:574` (`translate(exc, busy=False)`: a busy error is not translated); `tests/storage/test_purge_superseded_holder.py:700` (the test patches `fence_check` to raise `make_error("STO_DB_BUSY")`) |
| Scenario | A read in WAL mode can meet `SQLITE_BUSY`, for example while another connection rebuilds the wal-index after a crash, which is exactly when a successor takes the lease over. `read_txn` does not translate busy, so `fence_check` raises a raw `sqlite3.OperationalError`, which `recover_moved` does not catch. Once Task 21 puts `recover_moved` at the front of `on_acquire`, `try_acquire`'s `except BaseException` (`lease.py:504`) gives the lease back and re-raises a raw sqlite error out of the acquire. The `_recover` body already catches `sqlite3.Error` for its version read (`originals.py:635`), so the two reads of one call are classed differently. The test passes only because it injects an error that the real path never produces |
| Evidence | Probe `test_probe_recover_moved_raw_busy_at_fence`: with the connection's fence `SELECT` raising `sqlite3.OperationalError("database is locked")`, `recover_moved(A)` raised `sqlite3.OperationalError` (module `sqlite3`, no `code`) instead of returning 0 |
| Suggested fix | In `recover_moved`, catch `sqlite3.Error` beside `RagError` (re-raise corruption) as `_recover` does, and make the test raise a raw `sqlite3.OperationalError` from the connection rather than a `RagError` from a patched `fence_check` |

## R11-F3 A superseded holder's `recover_moved` puts back the current holder's in-flight purge: the purged object returns with no row and the report counts it freed

| Field | Content |
|---|---|
| ID | R11-F3 |
| Class | should-fix (severity minor) |
| Status | confirmed (probe) |
| Requirement | STO-143 ("the purge report counts each object once, so its `bytes_freed` is the sum over the objects deleted"); OPS-192 ("counts an object only once its file is deleted"); STO-143 (4) and (5) "a moved file that is already gone ... counts as done" |
| Where | `src/retrellysrag/storage/originals.py:619-652` (`_recover` lists, reads `stored`, then puts back, all after one fence read); `:433-442` and `:168-169` (step 4 counts a moved file found gone as freed) |
| Scenario | Holder A (generation 1) starts `recover_moved` (lease start, `collect_orphans` or the start of its own purge), passes its fence read and stalls past the lapse. B (generation 2) acquires and purges O: B moves O to `tmp/purge-O-b.tmp` and has not committed yet. A resumes, lists B's moved file, reads O's version as `stored` (B has not committed) and puts it back at `originals/<aa>/O`. B commits (row deleted, versions `purged`), finds its moved file gone, counts it as done, and reports O freed. O's bytes stay at their object path with no row and no `stored` version until `collect_orphans` removes them. The same end state follows when a superseded holder's step-2 move falls between B's `_recover` and B's move, and A's step 5 later puts it back. Nothing referenced is lost (STO-343 holds), but a purge the user asked for (possibly of a flagged secret, STO-142) leaves the content on disk while the report and the ledger say it was freed |
| Evidence | Probe `test_probe_superseded_recover_resurrects_successor_purge` (A and B on their own threads with per-thread purge mutexes, as the task's `[recover_moved]` test does): A returned 1 (put back), B returned `PurgeReport(purged=(O,), bytes_freed=15)`, the object existed at its path, `originals` had no row, and the version was `purged` |
| Suggested fix | In step 4, when the moved file is gone, check the object path: if an object is there with no `originals` row, delete it with the file retry rule (it is unreferenced after the commit). Count it freed only when a file was actually deleted. The STO-198 margin narrows the window but does not close it |

## R11-N1 Until Task 21 lands, M0's `collect_tmp` at lease start can delete a crash-left `purge-` file of a stored object

| Field | Content |
|---|---|
| ID | R11-N1 |
| Class | note |
| Status | confirmed (reading) |
| Requirement | STO-279 ("It skips `purge-*` files ... whatever their age"); STO-143 (`recover_moved` at each lease start) |
| Where | `src/retrellysrag/storage/maintenance.py:191-227` (no `purge-` skip; `collect_tmp_hook` runs at acquire) |
| Scenario | At d8976a7 nothing runs `recover_moved` at lease start, and `collect_tmp` deletes every corpus `tmp/` file older than 24 h. A holder killed between its move and its commit leaves `tmp/purge-O-*.tmp` with O still `stored`. If no purge or release of that corpus runs within 24 h, the next lease start deletes the only copy of a referenced original. Both halves belong to Task 21 (plan, "Ownership of choice 3's pieces"), so this is a sequencing point, not a Task 22 defect |
| Suggested fix | Keep Task 21 before any build that runs purges outside tests, and keep its planned test of a 48-hour-old `purge-` file surviving `collect_tmp` |

## R11-N2 The patched M0 crash test no longer tests a crash

| Field | Content |
|---|---|
| ID | R11-N2 |
| Class | note |
| Status | confirmed (reading) |
| Requirement | STO-061 ("a crash between the move and the commit leaves the moved file, which `recover_moved` puts back or deletes") |
| Where | `tests/storage/test_originals.py:257` (`test_crash_between_file_and_row_in_purge_leaves_a_row_to_finish__STO_061`) |
| Scenario | The patched test raises from `store.write`, so step 5 runs and puts the object back. That is a failure, not a crash: a killed process never reaches step 5. The test now checks STO-143 (5). The STO-061 crash clause is covered only by a hand-made `purge-` file in `test_recover_moved_after_crash__STO_343__STO_061`, and by Task 21's killed-holder test once it exists |
| Suggested fix | Rename the test or fix its docstring to say "a failure before the transaction". Leave the crash clause to Task 21's test, as the plan's ownership table says |

## R11-N3 The other three M0 patches still test their requirements; one assertion is missing

| Field | Content |
|---|---|
| ID | R11-N3 |
| Class | note |
| Status | confirmed (reading) |
| Requirement | STO-061, STO-143 (2), STO-197 |
| Where | `tests/storage/test_originals.py:198` (`test_file_before_reference`), `:312` (`test_purge_originals`), `:398` (`test_purge_rows_are_fenced`) |
| Scenario | `test_file_before_reference` checks that the row exists at the move and is gone at the deletion, which is STO-061's order. `test_purge_originals` now makes the move fail and checks `failed`, file and row kept, which is STO-143 (2). Patching the global `os.replace` reaches `replace_with_retry` on every system. `test_purge_rows_are_fenced` checks `LeaseLost` from the fenced transaction, the object back, and the rows and epoch unchanged. It does not assert that no `purge-` file is left. A step 5 that copies back instead of moving would pass it, but the new tests in `test_purge_superseded_holder.py` assert `purge_files() == []` after step 5. The plan's line "the M0 test `test_purge_originals__STO_143` still passes" could not hold unchanged, and the report states this |
| Suggested fix | Optionally add `assert not [p for p in (record.path / "tmp").iterdir() if p.name.startswith("purge-")]` to `test_purge_rows_are_fenced` |

## R11-N4 A `purge-` file whose name does not match is never recovered, collected or reported

| Field | Content |
|---|---|
| ID | R11-N4 |
| Class | note |
| Status | confirmed (reading; report deviation 8) |
| Requirement | STO-143 ("Only `recover_moved` handles `tmp/purge-*` files"); STO-279; STO-281 item 6 |
| Where | `src/retrellysrag/storage/originals.py:88` (`_MOVED_NAME`), `:591-602` |
| Scenario | `recover_moved` and `moved_pending` see only names that match `purge-<64 hex>-<id>.tmp`, while Task 21's `collect_tmp` skips every `purge-` prefix. Any other `purge-*` name (a hand copy, a sync tool's conflict copy such as `purge-<hash>-<id> (1).tmp`) stays forever and nothing reports it. Only this code creates such names, so the impact is small |
| Suggested fix | Task 21's `check_corpus` item 6 could list `purge-*` names that do not match, or `collect_tmp` could skip only names that match |

## Checked and found sound

- **No deletion of a referenced original.** `recover_moved` deletes a moved file only when no
  version is `stored` at its read. A version can become `stored` only through `record`, which
  needs the object at its path (`originals.py:309`). A put-back never replaces an object, so
  deleting a moved copy never removes the last copy of a referenced object. Purge-by-hash
  marks every `stored` version `purged` in the same transaction that deletes the row. Release
  re-reads the holders inside the fence (but see R11-F1 on its tests).
- **Crash at each step.** After the move and before the commit: a `purge-` file with the
  versions `stored`, which `recover_moved` puts back (tested). After the commit and before the
  deletion: a `purge-` file with no `stored` version, which `recover_moved` deletes (tested
  through the failed-delete path). Between `os.link` and the unlink of the moved name: two
  names for one inode, and the next put-back drops the moved name. Between the rename and
  `os.utime`: the file is safe once Task 21's prefix skip exists (R11-N1). Deviation 7 (no
  directory sync): every reverted rename leaves either an unreferenced object or a `purge-`
  file, and neither loses a referenced object.
- **Fence and lease against a superseded holder.** `fence_check` runs before any move in purge
  and release, and before any file is touched in `recover_moved` (tested for purge and
  `recover_moved`). The heartbeat rule runs through the real `WorkerLease` verifier (part 3 of
  the fence test proves that the check comes before the move). The row transaction is fenced
  by `write(lease=..., content=True)`. Step 5 also runs on `BaseException`. `LeaseLost` is not
  a `RagError`, so `recover_moved` does not swallow it.
- **No-clobber put-back.** On POSIX `os.link` refuses an existing target; on Windows
  `os.rename` raises `FileExistsError`. The no-link fallback can only replace bytes with the
  same bytes. The `[put]` test checks that the successor's inode is unchanged. A moved file
  that is already gone gives `gone`, never an error (the `[recover_moved]` variant).
- **Purge mutex.** One `threading.Lock` per `corpus_uid`, shared by every store object in the
  process and held from the first step to the last by all three methods. There is no
  lock-order deadlock with the worker lease: `_verify` and `_mark_lost` take the lease's
  `_mutex` only with `blocking=False`, so an `on_acquire` hook that waits on the purge mutex
  cannot deadlock with a purge thread inside `fence_check`. Across processes the fence
  decides, as SR-17 says.
- **`moved_pending`** takes no lock, lease or mutex, changes nothing, clamps a negative age to
  0, and skips a file that vanishes between the listing and the `stat`. Probe-confirmed
  behaviour of the task's test, which runs while another thread holds the mutex.
- **`PURGE_PREFIX` against `put`'s temporary files.** `put` names its files `<uuid7>.tmp`,
  which can never start with `purge-`, so Task 21's prefix skip cannot keep a partial `put`.
- **Release accounting.** Events carry the whole size per version and the report counts an
  object once. An object another version holds is never moved (the `_after_move` listing
  assertion). `has_secret` is recomputed for a kept object (STO-142). A named version whose
  move failed stays `stored` (in the code; untested, R11-F1).
- **Protocol additions** match the plan's Interfaces (`release`, `recover_moved`,
  `moved_pending`, `MovedObject` frozen with `content_sha256`, `size`, `age_s`).
  `STORAGE_RESULT_TYPES` is updated.
- **Logs** carry content hashes and counts, never paths or document text.
- **Runs:** `tests/storage/test_purge_superseded_holder.py` and
  `tests/storage/test_originals.py` pass on 3.13 and 3.12 (26 passed each). Every thread is
  joined in `finally`, every wait is an event with a 20 s bound, and no `sleep` is an assertion.

## Audit

Coordinator, 2026-12-02.

| Finding | Outcome |
|---|---|
| R11-F1 five guards survive their removal | Confirmed. Fix now: batch FB-9 adds a failing-on-mutant test per guard |
| R11-F2 raw busy error escapes `recover_moved` | Confirmed. Fix now (FB-9): treat a busy fence read like `STO_DB_BUSY`, tested on a real busy database |
| R11-F3 superseded holder puts back a purged object | Confirmed. Fix now (FB-9): purge must remove the content (it may be secret) |
| R11-N1 crash-left `purge-` file exposed to M0's `collect_tmp` | Closed by Task 21's `purge-` skip; Task 21 lands before any real use |
| R11-N2, N3 patched M0 tests | FB-9: rename the "crash" test; add the no-`purge-`-file assertion |
| R11-N4 malformed `purge-*` names never reported | Task 21 (tell it at dispatch): `check_corpus` reports them |

Task 20 waits for FB-9 and its short re-review (Task 20's expiry calls `release`).
