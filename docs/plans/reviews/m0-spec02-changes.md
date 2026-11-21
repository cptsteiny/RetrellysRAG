# Spec 02 changes after review R1 of M0 (owner agreement, 2026-11-21)

Spec `docs/specs/02-storage.md`, status now `in review`. No requirement ID was
removed or renumbered. New IDs: STO-197 and STO-198 (M0 range 170 to 281 of
spec 16's map).

| # | Change | Source | Requirement IDs touched |
|---|---|---|---|
| 1 | Corpus fence: `corpus_meta` row `lease_generation` (column `value`, 0 at creation, only rises). Raised as the first write of acquire step 6, in the recovery transaction. Every lease-carrying write (claim, checkpoint, finish, requeue at preemption and release, pause and cancel by the runner, every content write including the originals purge) runs a fence check inside its own `BEGIN IMMEDIATE` and raises `LeaseLost` on mismatch. Claim and checkpoint SQL rewritten. New generation is 1 plus the greatest of the registry row's number, the stored fence and the highest job number, in steps 3 and 5. The heartbeat thread starts before the step-6 transaction. A lapsed holder renews its heartbeat before any claim, content write or file write. STO-195's test also stalls a holder inside a unit's write transaction. STO-196 gains a lost-registry test. | R1-F1, R1-F3, R1-F12 | STO-053, STO-143, STO-161, STO-162, STO-165, STO-166, STO-190 (and acquire steps 3, 5, 6, Release), STO-195, STO-196, STO-197 (new), STO-198 (new); `corpus_meta` row list; section 21 M0 row |
| 2 | A pending `pause` or `cancel` takes effect when recovery, preemption or release returns a job to `queued`; applying a control resets `control` to `none`; a cancel wins over the crash-loop rule, a pause does not | R1-F6 | STO-164, STO-165, STO-166, Release paragraph |
| 3 | Migration header `-- foreign_keys: off`: foreign keys off before `BEGIN`, `foreign_key_check` before `COMMIT`, refuse on any violation, back on afterwards; fixture tests | R1-F9 | STO-251, STO-253 (step 4); section 4 settings table (`foreign_keys` row) |
| 4 | Backup copy goes to `<final>.tmp`, which a later attempt removes first; a target error is `STO_MIGRATION_FAILED` or `STO_MIGRATION_NO_SPACE`, never `STO_DB_CORRUPT` of the source; test with a partial temporary file | R1-F2 | STO-253 (step 3); STO-140 (file retry rule now also used by STO-253) |
| 5.1 | Counter write not atomic to a mapped reader (0.4 to 2 % mixed reads on three systems, each 8-byte counter whole); M1 reader must detect it | Task 7 | STO-111; open point 6 |
| 5.2 | Confirmed: temp file systems `apfs`, `ntfs`, `ext4`; `\\?\` paths; STO-193 lock behaviours; `F_FULLFSYNC` and `checkpoint_fullfsync` on macOS (checkpoint p50 8.5 ms on, 0.7 ms off); STO-233 on the Mac, 77.6 s, zero errors | Tasks 7, 11, 28 | STO-013, STO-014, STO-113, STO-140, STO-193, STO-233; section 4 settings table (new `checkpoint_fullfsync` row); open point 10 |
| 5.3 | Windows first open after a kill can fail with `disk I/O error`; M1 open path retries under STO-140's rule | Task 12 | Open point 10 (c) only (no M0 ID; an M1 number is needed) |
| 5.4 | Purge deletes files first, then rows; a re-run finishes a crash between | Task 15 | STO-061, STO-143 |
| 5.5 | Epoch reason `originals` for a purge | Task 15 | STO-151, STO-143 |
| 5.6 | Cancelling a `paused` job takes effect at once | Task 16, D-058 | STO-164; header adds D-058 |
| 5.7 | A lower `user_version` is refused too with `STO_SCHEMA_TOO_NEW` | Task 12 | STO-056 |
| 5.8 | Sync-folder names match a component that starts with the name | Task 11 | STO-013 |
| 5.9 | No holder after a step-5 takeover and a clean exit of the successor until the stalled process dies or notices (revisit in M1) | Task 17 | Open point 12; acquire step 5 refers to it |
| 5.10 | `full` check examines every placement for item 1 | Task 20 | STO-281; open point 13 (`data.check.sample_pct` now unused) |

New open points: 12 (above), 13 (`data.check.sample_pct` has no user), 14 (a
stalled holder's purge can still delete an object a successor's new version
references; the fence then keeps the row, which `check_corpus` reports).
