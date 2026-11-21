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

## Second revision (review `m0-spec02-review.md`, coordinator decisions)

No ID added or renumbered in this revision.

| Item | Change | Requirement IDs touched |
|---|---|---|
| M1 | `LeaseLost` by any route: roll back, stop heartbeat, run the Release registry update, free `worker.lock`, log at warning, no new unit; test that a stale holder meeting the fence frees the lock | STO-195; Heartbeat paragraph; step 6 |
| M2 | Restore and import `replace` set the fence to the restoring process's generation before the switch; tested with restore in M1 (section 21 rule) | STO-197 |
| M3 | Lease-carrying writes now include every runner change to `state`, `progress_json`, `pause_reason` or `control` (pauses for `disk`, `budget`, `consent`, `access`) and a retried `finish` | STO-197 |
| M4 | STO-195 test (b) reworded as proposed | STO-195 |
| M5 | First STO-196 test kills A (or resumes it until it frees the lock) before C acquires | STO-196 |
| M6 | STO-198 age is UTC wall clock minus the `heartbeat_at` this process last wrote; wall-clock-jump test | STO-198 |
| S1 | Base migration inserts the fence row with 0; step 6 inserts a missing row at the highest `jobs.lease_generation` before the raise | STO-197; step 6 |
| S2 | STO-198 and STO-143 "narrow, but do not close"; checks run outside any write transaction; STO-113 and STO-116 file work added; open point 14 widened to vector files | STO-143, STO-198; open point 14 |
| S3 | Claim SQL gains `cpu-heavy` skip and `kind IN (:handled_kinds)`; preemption only for a job the next claim could take | STO-161, STO-165 |
| S4 | Steps 3 and 5: corpus values unreadable, so release the lock (step 3), write nothing, return the error | Acquire steps 3, 5 |
| S5 | Backup copy errors: `STO_MIGRATION_NO_SPACE` or `STO_MIGRATION_FAILED` naming the backup; `STO_DB_CORRUPT` only if a `quick_check` of the source then fails; an unremovable leftover `.tmp` is `STO_MIGRATION_FAILED` | STO-253 |
| S6 | Empty fan-out directories removed after the purge commit | STO-143 |
| S7 | One code kept; hint now "Update the plugin, or reopen the database for writing so its migrations run (STO-056)" | STO-287 error table |
| S8 | A pause request records its `pause_reason` (`deferred` for a user pause); recovery keeps it; any final state resets `control` to `none` | STO-164, STO-166 |
| S10 | `[LIT]` figures now cite `docs/research/benchmarks/m0-platform-measurements.md` (counter probe, now 0.4 to 2.4 %; `checkpoint_fullfsync`; STO-233 Mac run; file-system names) | STO-013, STO-111, STO-233; section 4 table; open points 6, 10 |
| S11 | Not done as asked: no free M1 number has a fitting description. M1 ranges with free numbers are STO 303-319 ("disk usage; counts") and 321-339, 341-999 ("benchmarks"); 282-284 are all used. The three deferrals stay open points with their M1 design and test written out: 10 (c) Windows retry after a crash; 12 with the `released_at` fix adopted (judged sound, reasoning in the open point); 14 widened per S2. Each needs a fitting M1 range in spec 16's map (for example a new M1 range, or a widened description of 321-999) before it gets an ID | Open points 10 (c), 12, 14 |
| S12 | Prefix match only for `OneDrive`, `Dropbox`, `Google Drive`; exact match for `iCloudDrive`, `Mobile Documents`, `Box`, `Box Sync` | STO-013; open point 10 (a) |
| S13 | New header field `seq` at offset 160; three-write publication; reader accepts counters only between two equal even `seq` reads, else retries up to 100 `[CAL]` times, then SQLite; test with the counter probe | STO-111 (header table); open point 6 |
| S14 | Section 20 cross-key rule: `data.worker.lapse_s` at least 3 `[CAL]` times `data.worker.heartbeat_s`, else `CFG_VALUE_INVALID` (CFG-103, CFG-121) | Section 20 |
| S15 | `LeaseLost` is internal, never a catalogue code or tool result; a fence refusal logs at warning with both generations | STO-195, STO-197, STO-289 |

### Wording the coordinator must apply elsewhere

Spec 12 (S14): add the cross-key rule "`data.worker.lapse_s` is at least 3 `[CAL]`
times `data.worker.heartbeat_s`; a write or layer that breaks it is refused with
`CFG_VALUE_INVALID`" to the rows of both keys or to the owner's cross-key rules
(CFG-103).

Spec 13 (S9 and M2):

| Where | Now | Replace with |
|---|---|---|
| Section 2, first paragraph after the heading (line 38) | "(STO-160 to STO-168, STO-190 to STO-195)" | "(STO-160 to STO-168, STO-190 to STO-198)" |
| OPS-015 | "A `queued` job changes state at once;" | "A `queued` job changes state at once, and a `paused` job is cancelled at once (D-058, STO-164);" |
| OPS-015 | "A user `pause` sets `pause_reason = deferred`." | "A user `pause` records `pause_reason = deferred` with the request, and the pause keeps it whenever it is applied (STO-164)." |
| OPS-163 | (add at the end) | "Before the switch, the restored database's `corpus_meta.lease_generation` is set to the restoring process's own lease generation (STO-197), so a restored file never lowers the corpus fence." |
| Needs table | (add a row) | "Restore and import `replace` set the corpus fence to the restorer's generation / Spec 02, STO-197 / OPS-163, OPS-168" |
