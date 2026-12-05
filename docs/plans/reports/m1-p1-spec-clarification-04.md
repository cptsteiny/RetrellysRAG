# M1 P1 end-of-phase spec clarification: spec 04

| | |
|---|---|
| File | `docs/specs/04-retrieval-tiers.md` (Last changed 2026-12-04; status left `approved`) |
| Inputs | Review R9 and its audit (`docs/plans/reviews/m1-p1-r9-indexing-propagation.md`); reports `m1-p1-task-19.md`, `m1-p1-task-20.md`, `m1-p1-fb-12.md`, `m1-p1-fb-3.md`; kickoff deferred findings |
| Decisions | None changed. No new configuration key |

## Changes

| Item | Section | Change | IDs added (milestone) |
|---|---|---|---|
| 1 (R9-F1, Task 19 report) | 2.4 table | "Keyword row" stale when the `index_header` changes (commit or reprocess of a kept chunk) or a prefix becomes or leaves `valid`; "Vector" row names the re-embed list | none |
| 1 | 2.4, new paragraph "Where a change of index text is detected" | Detected by the transaction that makes the change, never by a scan: the commit or reprocess compares stored and incoming `index_header` of each kept chunk and passes differing ones in `changed`; the header is updated in place (spec 01 section 2.3, spec 02) and the keyword row follows; the embed job never hashes every chunk to find stale vectors | none |
| 1 | 2.5 intro | `index_changes(..., changed=())`; `changed` defined; `IndexDelta.reembed` added | none |
| 1 | TIR-025 (extended) | For each indexed `changed` chunk: keyword row replaced (`remove` then `add`, STO-283 dual writes follow); listed in `reembed` when dense is on; vector not orphaned | none (M1) |
| 1 | TIR-026 (extended) | `embed` named also when `reembed` is non-empty | none (M1) |
| 1, 2 (FB-3) | TIR-063 (rewritten) | Triggers now include a header change; the re-embed list lives in the `embed` job's parameters (one job for `active`, from M3 one for a `building` space), durable once enqueued; listed ids first, unindexed ones skipped, hash reuse kept. Narrowed: a chunk whose new vector is refused as unstorable (STO-100) has its row in that space orphaned and is not dense-findable there until re-embedded; it counts as wanting a vector and keyword search still finds it. Test sentence added | none (M1) |
| 3 (R9-F2) | 7.2, new TIR-125 | A `context_prefix` becoming `valid` (written, regenerated, `replaces`) or leaving `valid` (staled, tombstoned) passes its still-indexed support chunk in `changed`: keyword row rewritten, chunk listed for re-embed. First implemented in M4 | **TIR-125 (M4)** |
| 3 | 7.1 "Afterwards" row; TIR-123 | Cross-references to TIR-125 | none |
| 1, 3 | 15 milestone table | M1 row: `changed` input and re-embed list for header changes (TIR-025, TIR-063); a stray `|` that left TIR-007 outside the M1 cell fixed. M4 row: TIR-125 | none |
| 4 (R9-F5) | Open points, new 12 | No closure over dependents of a replaced or rewritten artifact; two options; placed in M5/M6 with spec 01 | none |
| (found while writing) | Open points, new 13 | Crash between commit and the after-commit enqueue loses the re-embed list (a chunk with a vector is not "wanting"); for FB-13 and P2 planning | none |

TIR-125 was checked free with a search of `docs/specs`, `tests` and `src` (no match for `TIR-125`).

## For other specs (not edited)

- DAT-162 ("re-embeds nothing") and ING-254 ("only new chunk identifiers are queued") read literally exclude re-embedding a kept chunk whose header changed. Their writers or the reviewer should qualify both with "unless its index text changed (TIR-063)".
