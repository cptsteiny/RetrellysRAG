# M1 P1 close: spec 02 edits (CH-015)

File: `docs/specs/02-storage.md` (status stays `approved`).

| Edit | Line |
|---|---|
| Header "Last changed" set to `2026-12-06 (CH-015)` | 6 |
| New row STO-348 (authorizer guard kept) after STO-345, section 11 | 340 |
| STO-282: after `recover_moved` (STO-143), added the `tmp/purge-*` clause citing STO-279 (the ID that states the skip; Q-18 said STO-280) | 451 |
| Section 21, M1 row: `STO-341 to STO-347` became `STO-341 to STO-348` (one place) | 592 |

Notes:
- The guard paragraph of STO-151 (line 335) describes the guard by statement-text tables and `total_changes`, and does not name the authorizer. STO-348 is worded as given ("the epoch guard's write watch"); the code installs it with `set_authorizer` (`src/retrellysrag/storage/corpus.py`).
- The STO-348 count: the phase map count (1,018 M1 requirements) is reported by spec_check; the coordinator should confirm the P1 count against the map.

Checks: `spec_check.py` exit 0 (defined 1893, undefined 0, range problems 0); `doc_check.py decisions` exit 0.
