# M1 P1 Task 22: Originals purge by a superseded holder

| | |
|---|---|
| Task | Task 22 of `docs/plans/2026-11-29-m1-p1-storage-core.md` (choice 3; review unit R11) |
| Requirements | STO-343 (originals part), STO-143, M1 parts of STO-061, STO-197, STO-198 |
| Status | Implemented; the new tests pass on 3.13 and 3.12. The section 6 patch to four M0 tests in `tests/storage/test_originals.py` was applied after the coordinator approved it; both files pass on 3.13 and 3.12 |
| Not committed | As instructed |

## 1. Files

| File | Change |
|---|---|
| `src/retrellysrag/storage/originals.py` | New purge order (move aside, fenced rows, delete), `release`, `recover_moved`, `moved_pending`, the per-corpus purge mutex `_purge_mutex`, `PURGE_PREFIX`, seams `_before_move` / `_after_move`, no-clobber put-back (`_place`, `_put_back`); module and `PurgeReport` docstrings updated to choice 3 |
| `src/retrellysrag/storage/protocols.py` | `MovedObject` (frozen dataclass: `content_sha256`, `size`, `age_s`); `OriginalsStore` gains `release`, `recover_moved`, `moved_pending`; `MovedObject` in `__all__` |
| `tests/storage/test_protocols.py` | `"MovedObject"` added to `STORAGE_RESULT_TYPES` only |
| `tests/storage/test_purge_superseded_holder.py` | New: 10 test functions (11 cases) |
| `tests/storage/test_originals.py` | Four M0 tests moved to the new purge order (section 6), added to this task's files by the coordinator |

## 2. Requirements now covered by passing tests

| Requirement | Tests (`tests/storage/test_purge_superseded_holder.py::`) |
|---|---|
| STO-343 | `test_stalled_purge_leaves_successor_object__STO_343__STO_143`, `test_successor_put_during_move_keeps_one_object__STO_343[put, recover_moved]`, `test_moved_object_survives_collect_tmp_while_in_flight__STO_343__STO_279`, `test_recover_moved_after_crash__STO_343__STO_061` |
| STO-143 | the above, plus `test_purge_by_current_holder_completes__STO_143`, `test_moved_pending_lists_hash_size_and_age__STO_143`, `test_release_originals_per_version__STO_143`, `test_purge_error_classes__STO_143__STO_288`, `test_recover_moved_error_classes__STO_143` |
| STO-061 (move-aside order) | `test_recover_moved_after_crash__STO_343__STO_061` |
| STO-197 (fence read before the move) | `test_purge_reads_fence_before_moving__STO_143__STO_197` part (1) |
| STO-198 (heartbeat rule before the move) | same test, part (3), with a real `WorkerLease` (plan map: "heartbeat clause asserted there too") |
| SR-17 (purge mutex) | same test, part (2); `test_moved_pending_lists_hash_size_and_age__STO_143` (no mutex taken) |

`STO_279` in one test name is the plan's name; the `collect_tmp` skip itself is Task 21's. Here it
passes because step 2 sets the moved file's modification time to now (a mutant without `os.utime`
fails it).

## 3. Red run (step 2), on HEAD in a scratch worktree

`git worktree add --detach <scratch>/wt22 HEAD` (HEAD was 2c5dec7), new test file copied in,
`timeout 600 uv run pytest tests/storage/test_purge_superseded_holder.py -q`; exit 1:

```
FAILED ...::test_stalled_purge_leaves_successor_object__STO_343__STO_143
    E FileNotFoundError: ... corpora/alpha/originals/52/52c39356...   (M0: A deleted O; the row stayed)
FAILED ...::test_successor_put_during_move_keeps_one_object__STO_343[put]
    E AssertionError: assert 0 == 1  where [] = purge_files()           (no move aside in M0)
FAILED ...::test_successor_put_during_move_keeps_one_object__STO_343[recover_moved]
    E AttributeError: ... has no attribute '_purge_mutex'
FAILED ...::test_moved_object_survives_collect_tmp_while_in_flight__STO_343__STO_279
    E assert 0 == 1  (no moved file)
FAILED ...::test_recover_moved_after_crash__STO_343__STO_061
    E AttributeError: 'DirOriginalsStore' object has no attribute 'moved_pending'
FAILED ...::test_moved_pending_lists_hash_size_and_age__STO_143
    E assert False where False = wait(20.0)                         (no `_purge_mutex`)
FAILED ...::test_release_originals_per_version__STO_143
    E AttributeError: 'DirOriginalsStore' object has no attribute 'release'
FAILED ...::test_purge_reads_fence_before_moving__STO_143__STO_197
    E AttributeError: module ... has no attribute '_purge_mutex'
FAILED ...::test_purge_error_classes__STO_143__STO_288
    E FileNotFoundError: ... originals/8c/8c96d76f...                 (disk full: M0 had deleted the file)
FAILED ...::test_recover_moved_error_classes__STO_143
    E AttributeError: 'DirOriginalsStore' object has no attribute 'recover_moved'
10 failed, 1 passed, 1 warning in 21.06s
```

The first test fails for the reason the plan names (M0 deletes O before the refused transaction,
leaving the row with no file). `test_purge_by_current_holder_completes__STO_143` passes on HEAD:
it is a no-regression check of the commit path (M0 already deletes the object, counts it once and
removes the fan-out directory; "no `purge-` file left" is vacuous there). Stated, not hidden.

Mutants run against the final tests (scratch worktree, each reverted after): no `os.utime` (1
failed); no step-5 move back (3 failed); no fence read in `recover_moved` (2 failed); no mutex in
`recover_moved` (1 failed); no fence read in `purge` (2 failed); `os.replace` in place of the
no-clobber put-back (1 failed, after an inode assertion was added); `release` moving objects
another version holds (1 failed, after a `_after_move` listing assertion was added).

## 4. Commands and results

| Command | Result |
|---|---|
| `uv run ruff format` and `uv run ruff check` on the four files | 1 file reformatted, then clean; `All checks passed!`, exit 0 |
| `timeout 600 uv run pytest tests/storage/test_purge_superseded_holder.py tests/storage/test_originals.py tests/storage/test_protocols.py tests/storage/test_maintenance.py -q` | exit 1: **4 failed, 145 passed**. The 4 are the M0 tests of section 6 |
| same with `uv run --isolated --python 3.12 pytest ...` | exit 1: the same 4 failed, 145 passed |
| Scratch worktree with this task's files plus the section 6 patch: `uv run --isolated --python 3.13 / 3.12 pytest tests/storage/test_originals.py tests/storage/test_purge_superseded_holder.py tests/storage/test_protocols.py -q` | exit 0 on both: 130 passed |
| The patched M0 tests against HEAD's `originals.py` | 4 failed, 11 passed (they test the new order) |
| `timeout 600 uv run pytest tests/docs tests/tools -q` | exit 0, 320 passed |

Other agents work in the tree (FB-5, FB-6, FB-7), so only these directories were run; the
whole suite is the coordinator's.

## 5. What was built

Steps follow STO-143 and the plan's Task 22 list.

- **`purge(content_hashes, lease)`**: lease verified (refuse before reading, M0), then under the
  purge mutex: hashes with an `originals` row; none: return an empty report. `fence_check` (heartbeat
  rule plus fence read, outside any write transaction), `recover_moved`'s body, `_before_move`, each
  object moved with `replace_with_retry` to `tmp/purge-<sha256>-<uuid7>.tmp` and `os.utime` set to
  now, `_after_move`, then the fenced row transaction as M0 (events with the object's size, rows
  deleted, epoch `originals`). After the commit the moved files are deleted with the file retry
  rule and empty fan-out directories removed. Any exception from the transaction (including
  `BaseException`) puts every moved file back (step 5), then re-raises.
- **`release(source_version_ids, lease)`**: the named versions that are `stored`; objects that no
  version outside the named ones holds as `stored` are moved; the transaction re-reads both
  inside the fence: each named version still `stored` becomes `purged` with an event whose
  `bytes_freed` is the object's size when the object is freed, else 0; a freed object's row is
  deleted; a kept object's `has_secret` is recomputed (STO-142). A named version whose object
  could not be moved stays `stored` (the next expiry pass retries it, DAT-077).
- **`recover_moved(lease)`**: under the mutex, `fence_check`, then each `tmp/purge-<64 hex>-*.tmp`:
  put back when its hash has a `stored` version (an object already at the path wins: the moved copy
  is deleted), else deleted. Returns the number of files moved back.
- **`moved_pending()`**: `os.scandir` of `tmp/`, `MovedObject(hash, size, now - mtime)`; no
  lease, mutex, lock or database.
- **Put back without replacing** (`_place`): Windows `os.rename` (refuses an existing target);
  POSIX `os.link` then unlink of the moved name (link refuses an existing target); a file system
  without hard links (`EPERM`, `ENOTSUP`, `EXDEV`, ...) falls back to an existence check and
  `os.replace`.

## 6. Four M0 tests encoded the old order (patch applied)

`tests/storage/test_originals.py` is not in Task 22's files, and four of its tests assert M0's
delete-before-commit order, which STO-061 and STO-143 (as revised) reverse. The plan says
"the M0 test `test_purge_originals__STO_143` still passes"; it cannot, because its failure
injection makes `_unlink` fail on the object's path, and the object is now moved, never unlinked
at that path. The failing tests and why:

| Test | M0 assertion | Spec text now |
|---|---|---|
| `test_file_before_reference__STO_061` | the row exists when the file is deleted | STO-061: "first moves each object into the corpus's `tmp/`, then commits the rows, then deletes the moved files" |
| `test_crash_between_file_and_row_in_purge_leaves_a_row_to_finish__STO_061` | after a failure before the transaction the file is gone; the rerun frees 0 bytes | STO-143 (5): "If the transaction is refused (`LeaseLost`) or fails, it moves each moved file back" |
| `test_purge_originals__STO_143` | a failing `_unlink` of the object path makes it `failed` | STO-143 (2): "an object that cannot be moved keeps its file and its row and is reported as failed" |
| `test_purge_rows_are_fenced__STO_143__STO_197` | fence raised inside `_unlink` (before the transaction in M0); file gone afterwards | the deletion now follows the commit; with the fence raised after the move, the object goes back |

Proposed patch (verified: passes with this task's code on 3.13 and 3.12, fails on HEAD's code). It
keeps each test's intent and moves the injection to the new step:

```diff
@@ def test_file_before_reference__STO_061
-    # A purge deletes the file while the row still exists, and the row after.
+    # A purge moves the file aside while the row still exists, commits the rows, then deletes
+    # the moved file (STO-061, STO-143).
     seen: dict[str, object] = {}
+    real_move = originals_module.replace_with_retry
     real_unlink = originals_module._unlink
 
+    def moving(src: Path, dst: Path) -> None:
+        seen["row_when_moving"] = _count(store, "originals")
+        real_move(src, dst)
+
     def watching(path: Path) -> None:
         seen["row_when_deleting"] = _count(store, "originals")
         real_unlink(path)
 
+    monkeypatch.setattr(originals_module, "replace_with_retry", moving)
     monkeypatch.setattr(originals_module, "_unlink", watching)
     originals.purge([ABC], lease=Token())
-    assert seen["row_when_deleting"] == 1 and _count(store, "originals") == 0
+    assert seen["row_when_moving"] == 1 and seen["row_when_deleting"] == 0
+    assert _count(store, "originals") == 0
@@ def test_crash_between_file_and_row_in_purge_leaves_a_row_to_finish__STO_061
-    assert not originals.exists(ABC) and _count(store, "originals") == 1
-    # Running the purge again finishes the work: the file is already gone.
+    # M1 (STO-143 step 5): the moved object went back; the row stays.
+    assert originals.exists(ABC) and _count(store, "originals") == 1
+    assert not [p for p in (record.path / "tmp").iterdir() if p.name.startswith("purge-")]
+    # Running the purge again finishes the work.
     report = originals.purge([ABC], lease=Token())
-    assert report.purged == (ABC,) and report.failed == () and report.bytes_freed == 0
+    assert report.purged == (ABC,) and report.failed == () and report.bytes_freed == 3
@@ def test_purge_originals__STO_143
     stuck_path = record.path / stuck.storage_ref
-    real_unlink = originals_module._unlink
+    real_replace = os.replace
 
-    def failing(path: Path) -> None:
-        if path == stuck_path:
+    def failing(src, dst):  # type: ignore[no-untyped-def]
+        if Path(src) == stuck_path:
             raise PermissionError("sharing violation")
-        real_unlink(path)
+        real_replace(src, dst)
 
-    monkeypatch.setattr(originals_module, "_unlink", failing)
-    monkeypatch.setattr(originals_module, "_sleep", lambda seconds: None)
+    monkeypatch.setattr(os, "replace", failing)
+    monkeypatch.setattr(durable, "_sleep", lambda seconds: None)
@@ def test_purge_rows_are_fenced__STO_143__STO_197
-    """A successor that raises the fence between the deletes and the row transaction: the rows
-    stay (the file is gone; `check_corpus` reports it and the successor's purge finishes it)."""
+    """A successor that raises the fence between the move aside and the row transaction: the
+    rows stay and the object goes back to its path (M1, STO-143 step 5)."""
     store, originals, record = env
     _stored_version(store, originals, record, b"abc", "file:a")
     successor = SqliteCorpusStore.open(record, "write", store._cfg)
-    real_unlink = originals_module._unlink
+    real_move = originals_module.replace_with_retry
 
-    def unlink_then_lose(path: Path) -> None:
-        real_unlink(path)
+    def move_then_lose(src: Path, dst: Path) -> None:
+        real_move(src, dst)
         _set_fence(successor, Token.generation + 1)
 
-    monkeypatch.setattr(originals_module, "_unlink", unlink_then_lose)
+    monkeypatch.setattr(originals_module, "replace_with_retry", move_then_lose)
     try:
         epoch = store.epoch().epoch
         with pytest.raises(LeaseLost):
             originals.purge([ABC], lease=Token())
-        assert not originals.exists(ABC)
+        assert originals.exists(ABC)
```

**Applied.** The coordinator added `tests/storage/test_originals.py` to this task's files, and
the patch was applied as shown (`git apply`, no other change). Then:

| Command | Result |
|---|---|
| `uv run ruff format tests/storage/test_originals.py` / `uv run ruff check tests/storage/test_originals.py` | left unchanged, exit 0 / `All checks passed!`, exit 0 |
| `timeout 600 uv run pytest tests/storage/test_originals.py tests/storage/test_purge_superseded_holder.py -q` | exit 0, 26 passed |
| `timeout 600 uv run --isolated --python 3.12 pytest tests/storage/test_originals.py tests/storage/test_purge_superseded_holder.py -q` | exit 0, 26 passed |

## 7. Check-then-act windows and how each is closed

| Window | Closed by |
|---|---|
| Fence read, then the move (a successor acquires between them) | Not closable by a read; the move is harmless to a successor: its `put` finds the object gone and writes it again, and the refused transaction puts the moved file back or drops it (STO-143, STO-343). Test: `test_stalled_purge_leaves_successor_object`, `test_successor_put_during_move_keeps_one_object[put]` |
| Move back: "is an object at the path?" then the rename | No check: `os.rename` (Windows) and `os.link` (POSIX) refuse an existing target atomically; the object at the path wins and the moved copy is dropped. Test asserts the successor's inode is unchanged. Residual: a file system without hard links falls back to check-then-`os.replace`; the only possible occupant is the same bytes (the path is the hash), so no content changes |
| A successor's `recover_moved` and the stalled holder's step 5 on the same moved file | Either may find the file gone; each treats `FileNotFoundError` on the moved file as done (`gone`), never an error. Test: `[recover_moved]` variant raises only `LeaseLost` |
| `recover_moved` and a purge of the same process | The per-corpus purge mutex (SR-17), held from the first step to the last by `purge`, `release`, `recover_moved`. Test: part (2) of `test_purge_reads_fence_before_moving` (the recoverer waits, then finds nothing) |
| `release`'s "held by another version?" read, then the move | Re-read inside the fenced transaction; an object found held there keeps its row and goes back after the commit (step 4 path). Another process cannot change it without raising the fence |
| `recover_moved`'s "stored version?" read, then put back or delete | Under the mutex and after the fence read; a successor that acquires between them makes this holder's later writes fail, but a put back or deletion here is safe either way: a deleted file had no `stored` version at the read, and only a fenced commit (with a fresh `put`, which writes the object anew) could add one |
| The heartbeat rule | `fence_check` runs the installed verifier, which renews a heartbeat older than `lapse_s - heartbeat_s` before proceeding (STO-198); tested with a real `WorkerLease` and a moved wall clock |

## 8. Error classes tested

| Boundary | Error | Class | Test |
|---|---|---|---|
| purge/release step 1 | `LeaseLost` (fence or heartbeat) | stop before any move | `test_purge_reads_fence_before_moving` (1), (3) |
| purge step 3 | `LeaseLost` | files moved back, raised | `test_stalled_purge...`, `test_successor_put...` |
| purge step 3 | `STO_DISK_FULL` | as `LeaseLost` for the files, raised | `test_purge_error_classes` |
| purge step 2 | persistent sharing error | retried `REPLACE_RETRIES + 1` times, then `failed`, file and row kept | `test_purge_error_classes` |
| purge step 4 | moved file cannot be deleted | left, not in `bytes_freed`, listed by `moved_pending`, deleted by the next `recover_moved` | `test_purge_error_classes` |
| `recover_moved` | `LeaseLost` at the fence | propagates, no file touched | `test_recover_moved_after_crash` |
| `recover_moved` | `STO_DB_CORRUPT` | propagates, no file touched | `test_recover_moved_error_classes` |
| `recover_moved` | `STO_DB_BUSY` at the fence read | warning, nothing touched, returns 0 | `test_recover_moved_error_classes` |
| `recover_moved` | persistent sharing error on one file | warning with its hash, left, skipped; others processed | `test_recover_moved_error_classes` |

## 9. Deviations and assumptions

1. **`MovedObject` is defined in `protocols.py`** (as the plan says), but `protocols.py` imports
   `originals.py`, so `originals.moved_pending` imports it inside the function (and under
   `TYPE_CHECKING` for the annotation). `storage/__init__.py` does not re-export it (not in this
   task's files). Alternative: define it in `originals.py` and import it into `protocols.py`, as M0
   does for `PurgeReport`.
2. **An empty purge or release checks nothing** (M0 behaviour, kept): with no hash that has an
   `originals` row (no named version `stored`), it returns an empty report without the fence read or
   `recover_moved`. STO-143 (1) says the purge "reads the fence ... then it runs `recover_moved`";
   the M0 contract test `test_purge_ignores_an_object_with_no_row__STO_143` (in `test_protocols.py`,
   whose corpus has no fence set) requires this short-circuit. The lease start and `collect_orphans`
   still run `recover_moved`.
3. **`PurgeReport` for `release`**: `purged` lists content hashes whose rows were deleted (as for
   `purge`), not version ids; `failed` lists hashes that could not be moved. A caller that needs the
   released versions reads them. `bytes_freed` counts an object only once its moved file is deleted
   or found gone (OPS-192: "which counts an object only once its file is deleted").
4. **`recover_moved` returns the number of files moved back**; a moved copy dropped because an
   object was already at the path is not counted.
5. **`recover_moved` swallows a non-corrupt error of the fence read** (warning, returns 0,
   nothing touched), following the plan's "Only `LeaseLost` (the fence) and `STO_DB_CORRUPT`
   propagate". Inside `purge` and `release` the fence read is their own and every error propagates.
6. **An object already missing at the move** (an M0-era crash) has its rows purged with
   `bytes_freed` 0, as M0 did.
7. **No directory sync after the moves.** A rename that a power loss reverts leaves either the
   object at its path with rows purged (an unreferenced object for `collect_orphans`, STO-282) or
   a `purge-` file for `recover_moved`; neither loses a referenced object.
8. **A `purge-` file whose name does not match `purge-<64 hex>-<id>.tmp`** is ignored by
   `recover_moved` and not listed by `moved_pending`; with Task 21's prefix skip in `collect_tmp`
   it would stay until removed by hand. Task 21 and R11 may want `check_corpus` to report such names.
9. **Test of the `[recover_moved]` variant**: B stands for another process, so the test gives
   B's thread its own purge mutex (`_purge_mutex` patched to a per-thread lock); in one process the
   mutex would make B wait for A (that case is part (2) of the fence test).
10. The heartbeat part uses a real `WorkerLease` in-process with a stalled heartbeat thread, a moved
    `_wall_now`, and a successor written directly into the registry row; no child process.

## 10. What only CI can confirm

- Windows: `os.rename` refusing an existing target with `FileExistsError` in `_place`, and the
  sharing-error paths with real handles (the tests inject `PermissionError`).
- Windows `st_ino` (file index) in the inode assertion of `[put]`.
- Linux: `os.link` on the runner's file system (expected to work; the fallback is untested on a
  real link-less file system).
- Timing on 2- or 3-core runners: all waits use events with a 20 s bound and `wait_for`; no sleep
  is an assertion.
