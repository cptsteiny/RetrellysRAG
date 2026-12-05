# M1 P1 end-of-phase spec clarification: spec 02

File: `docs/specs/02-storage.md` (Last changed 2026-12-04). No decision in the decision log changes
(D-051 unchanged for item 6). No requirement ID is added, renumbered or withdrawn. New text that
states testable behaviour sits inside existing requirements or in prose tied to them.

| Item | Source | Section | What changed |
|---|---|---|---|
| 1 | R1-F7 | 18, `KeywordIndex` row | Operations aligned with the protocol: `add`/`remove` with `table`, `search(expression, weights, limit, filters, notices)`, `trigram_search(substring, limit)`, `count`, `available`. No `rebuild`; the keyword index is rebuilt by the STO-283 job that `Maintenance.rebuild_keyword_index` enqueues |
| 1 | R1-F7 | 18, `VectorIndex` and `Maintenance` rows | `wanting`, `publish` added; `rebuild(fingerprint, compact)` with compaction as `compact` true, no separate `compact`. `Maintenance` names `rebuild_keyword_index` instead of `rebuild_*` |
| 1 | R1-F7 | 6, STO-095 | `KeywordIndex.search` filters hold the source set and searchable rule; `as_of` arrives with the query path, applied through `chunk_placements` |
| 1 | R2-F5 | 12, STO-164 | The requeue paths that apply a pending control now include the open-failure requeue (STO-341) and the busy requeue, with STO-166's order for recovery and the open-failure requeue |
| 2 | R4-F7 | 6, STO-094; 14, STO-255 (text and test); open point 18 | Substring lookup is outside STO-255: `trigram_search` reads the current tables during a running or pending rebuild, keeps only chunks with a `chunk_fts` row, carries no notice, and returns nothing while the recorded options say no trigram. Open point 18 marked settled; the caller of `trigram_search` stays spec 04's to name |
| 3 | FB-3 | 5, `embeddings` row | Index `embeddings_live` listed (four columns, partial on `orphaned_at` null, named with `INDEXED BY`; a migration that rebuilds `embeddings` recreates it, FB3-F1) |
| 3 | FB-3 (deviation 4) | 7, STO-109 | A refused re-embed orphans the id's row in that space, so the chunk is not dense-findable there until embedded again (matches spec 04 TIR-063 as revised in parallel) |
| 4 | FB5-N1, FB1-F1 audit | 14, report-only read paragraph and its tests | No `readonly_shm` and why; a report-only read may create or change `-shm` only, never the database or an existing `-wal`; the clean-close race may leave an empty `-wal` and a `-shm`. Test text: database and `-wal` unchanged, no other file but `-shm`; a writer opened in the same process during and after the probe writes |
| 4 | FB-5 open part, Task 23 open point 1 | 16, STO-288; STO-289; code table | New code `STO_DB_READONLY` (error, not retryable) for `SQLITE_READONLY` on a corpus or registry write; boundary: fail, not retry (handler fails its job; a runner job change stays pending to the next tick); distinguished from `STO_REGISTRY_READONLY`; the read-only registry `-wal`/`-shm` case and its required behaviour with a test. Logged at error. The catalogue count of STO-287 goes from 23 to 24 |
| 5 | R5-F7 | 19.1, STO-342 | States that a clean release older than `lapse_s` turns a step-2 race into a lock-less takeover, why it is safe, and its cost |
| 6 | R8-F7, owner 2026-12-03 | 7, STO-100; 8, STO-121 | Score is the dot product of the normalized float32 query with `float32(stored value)`, equal to cosine up to float16 rounding; near-ties may order differently. STO-121's brute-force reference uses that score |
| 7 | RF11-N3 | 8, header table (`epoch`); exact search step 1; STO-111 (mutation steps); STO-117; acquire step 6 | Counters' `epoch` never decreases (larger of stored and read). Search scores the snapshot's SQLite rows when the file's counters are newer than the snapshot. Lease-start checks: `sqlite_sequence` raise to `high_water`; "ahead of SQLite" tests (epoch, missing live ids); invalidation by odd `seq` as a new mutation step, plus a rebuild. Known residue stated |
| 7 | RF11-N1 | 8, STO-111 | Torn-append guarantee: rows and ids are flushed and fully synced before the first counter write; a failed sync writes no counter; test by recorded file-operation order. Code fix: FB-13 |
| 8 | RF10c-N3 | 4, STO-055 | Each of the 4 tries waits the busy timeout; worst case 4 x timeout + 0.75 s, 120.75 s at the default; named the busy budget |
| 8 | RF10c-F1, FB-10 | 12, new paragraph "Busy jobs"; open point 20 | Hold = one tick + `min(run, busy budget)`, tick formula, budget read at loop start, idle rule, the accepted alternation limit with a test. Open point 20: the owner's busy-forever question and the round-robin schema option |
| 9 | R9-F1 | 5, `chunks` row; 6, STO-093; section 21 needs table; open point 19 | `index_header` updatable in place by `ChunkRepo.set_index_header` in the committing transaction; the keyword row follows through `index_changes(changed=...)`; prefix becoming or leaving `valid` replaces the row (TIR-125). The re-embed list (`IndexDelta.reembed`) is not a storage table: it lives in the `embed` job's parameters (TIR-063). Open point 19: a crash between commit and enqueue loses the request |
| 10 | Task 21 deviations 2, 3, 4 | 16, STO-283 | Unit keys carry the round number (`r<n>:start`, `r<n>:<first id>`, `r<n>:swap`); start-over also on a `covered_upto` mismatch (defensive); the swap checks its own epoch raise (DDL is invisible to the guard) |
| 10 | Task 21 deviation 5, open point 1 | 6, new paragraph; open point 21 | bm25 totals drift after replaced rows in the contentless-delete `chunk_fts`, stated as a known property with the measured figures; open point 21 for P4 (remedy; whether plain deletes drift) |
| all | | 21, M1-part list | STO-055 and STO-191 (busy hold), STO-164 (controls at the new requeues), STO-288 (`STO_DB_READONLY`) added to the M0 requirements with an M1 part |
| all | | header | Last changed 2026-12-04 |

Requirement IDs added: none.

Notes for the coordinator:

- Spec 04 TIR-055 still says "Scores are cosine similarity, because stored vectors are
  L2-normalized (STO-100)"; it should follow item 6's wording. Spec 04 was not edited.
- Open point 19 is a gap in spec 04's TIR-063 (the re-embed list is durable only once enqueued
  after the commit); spec 02 records it but does not settle it.
- The catalogue (`storage/codes.py`) and the STO-287 count test need `STO_DB_READONLY` before the
  spec is committed, or CI's STO-287 check goes red (as happened with `STO_KEYWORD_REBUILDING`).
