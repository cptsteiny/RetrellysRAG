# M0 Task 15: Originals store

Status: tests pass on macOS (uv-managed Python). Not committed.

## Files

Created: `src/retrellysrag/storage/originals.py`, `tests/storage/test_originals.py`,
`tests/support/originals_fixtures.py`, this report. No existing file was changed.

## Requirements covered by passing tests

STO-003, STO-061, STO-140 (atomic put, order of fsync and replace, retry rule through
`replace_with_retry`), STO-142, STO-143, STO-288 (disk full on write and on fsync), STO-053
(purge needs a lease). Review Focus 4 is `test_disk_full_during_put__STO_288__STO_140`.

## Decisions and points for the owner

1. Lease. `record` runs inside the caller's document transaction (a `content=True` write, so the
   caller holds the lease). `purge` opens its own write and is a content write (STO-053, STO-190):
   it takes `lease=` (keyword, default None) and raises `LeaseLost` without a valid one. The lease
   is checked before any file is deleted, through `SqliteCorpusStore._verify_lease` (private, same
   package). Tests install an accepting verifier with `set_lease_verifier`. Task 20's Protocol
   must carry the `lease` keyword on `purge`.
2. Epoch. `record` changes `source_versions`, so the caller's transaction must call `bump_epoch`
   (the guard of MST-123 enforces it). `purge` bumps the epoch itself with reason `originals`,
   which is not in the STO-151 table. Open point: add the row to STO-151 (or name another reason).
3. Order in purge. STO-061 says a file is removed after the transaction that stops referencing it;
   STO-143 and the plan say files first, rows after (needed so that "a file that fails to delete
   keeps its row"). Implemented STO-143. A crash between leaves a row whose file is gone (STO-281
   check 6), not an unreferenced file as the plan says; running the purge again finishes it
   (tested). Open point: align the wording of STO-061.
4. `bytes_freed` in each `original_purged` event is the object's size, so two versions sharing an
   object each carry it; the report's `bytes_freed` counts the object once. A file already gone
   frees 0.
5. `record` sets `source_versions.original_has_secret` for that version and recomputes
   `originals.has_secret` as the OR over stored versions (STO-142). It writes no
   `original_stored` ledger event (DAT-073: only when stored after the version existed); the
   backfill caller (spec 03, OPS-196) writes it. It raises `FileNotFoundError` for a missing file
   and `ValueError` for a missing version or one holding other bytes.
6. `purge` ignores hashes with no `originals` row; a hash that is not 64 lowercase hex raises
   `ValueError` (also in `open` and `exists`). `put` runs in `tmp/` of the corpus directory
   (created on demand); the temporary file is removed on any exception.
7. The `OriginalsStore` Protocol is not defined here (Task 20 owns `protocols.py`). `usage()`
   is the sum of `originals.size_bytes` (each object once).
8. Windows and Python 3.12 were not run here. Files are closed before replace and delete.
