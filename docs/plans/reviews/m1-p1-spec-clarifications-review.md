# Spec review: P1 Task 1 clarifications and D-107 to D-109

| | |
|---|---|
| Files | `docs/specs/02-storage.md`, `01-data-model-and-provenance.md`, `03-ingestion.md`, `04-retrieval-tiers.md`, `15-security-and-privacy.md` (working tree against 7c54e30) |
| Reviewer | `spec-reviewer` (Opus, high), 2026-11-29; recorded by the coordinator, since the reviewer writes no file |
| Checked against | the decision log (D-101 to D-109 in detail), the master spec, P1 plan Task 1 and choices 1 to 4, specs 11, 13, 14, 16 |
| Result | 10 must-fix, 16 should-fix, 4 notes. Every Task 1 row, the three consistency edits and the `artifact_seq_high` row are present; headers right; no ID renumbered or reused; every new number labelled |

## Findings

| # | Severity | Where | Finding | Proposed fix |
|---|---|---|---|---|
| SR-1 | must-fix | 02 STO-111, STO-120 | A holder that gets `worker.lock` late appends only its next batch; the rows the delta served fall below the new `high_water` and leave both the file and the delta | Append writes every non-orphan row above `high_water`, in `embedding_id` order; acquire step 6's vector-file steps append the delta |
| SR-2 | must-fix | 02 STO-111 against STO-116, STO-282, STO-124, STO-107 | Unclear whether creating a file or removing an old generation needs `worker.lock` | Creating, appending, tombstoning, rebuilding, renaming, and removing a file at or above the current generation or a `*.vec.*.tmp` need it; removing a generation below the current one does not |
| SR-3 | must-fix | 02 STO-283 | "`covered_upto`, the highest index id its units have written" loses a row whose id had no row when its unit ran | The upper end of the id range the committed units processed; units take consecutive ranges |
| SR-4 | must-fix | 02 STO-283, 04 TIR-025 | Dual writes live only in the indexing entry point, but STO-096, STO-169 and prefix replacement also write keyword rows | `KeywordIndex.add` and `remove`, whoever calls them, apply the change to the new tables with the row's options; TIR-025 says so |
| SR-5 | must-fix | 02 STO-094 | A `LIKE` pattern with no run of 3 literal characters scans every chunk through the content table, returning chunks that are not indexed | Require a run of 3 or more characters without `%` or `_`; keep only rows whose chunk has a `chunk_fts` row |
| SR-6 | must-fix | 13 OPS-250, 11 PLG-164 | Both still say a corpus migrates only at a write-open by the lease holder; OPS-250's audit event needs a writable registry | Reword both to the read path of STO-253; the audit event is written when the registry is writable, otherwise at its next writable open |
| SR-7 | must-fix | 01 DAT-077, 02 STO-143 | STO-143 purges per object, not per version; a crash between expiry and release leaves the version `stored` | A per-version `release_originals(source_version_ids)`; the next expiry pass releases an `expired` version still `stored` |
| SR-8 | must-fix | 02 STO-111 | The late `holds_os_lock = 1` write, if unconditional, can mark a successor's row | Conditional `UPDATE ... WHERE holder_id = ? AND generation = ?`; zero rows is `LeaseLost` and the lock is freed |
| SR-9 | must-fix | 15 SEC-301 | The decisions' duty for a release that ships a bundle (licence texts, LGPL source offer) is not stated | Append it to SEC-301 |
| SR-10 | must-fix | 02 STO-346 | "the base script only" leaves a new query log one version behind when a `0002` exists | A version-0 log gets every script from `0001` (no backup copy) |
| SR-11 | should-fix | 02 section 14, registry row | Departs from choice 4 for the registry without a testable mechanism | Each registry repository declares the version it needs; below it, `STO_SCHEMA_TOO_NEW`; test a read-only registry one version behind |
| SR-12 | should-fix | 02 read-path table, corpus row | "first read" could mean once per process; other migration errors unstated | "Before any read while `user_version` is below the code's"; other migration errors reach the read as they are |
| SR-13 | should-fix | 02 STO-198 | Overstates the guarantee | Two processes never write one file; a holder that lost the lease but holds `worker.lock` may finish appends of committed rows, which STO-117 keeps harmless |
| SR-14 | should-fix | 02 STO-283 | A failed or cancelled rebuild leaves dual writes running forever; units ignore `index.lexical`; the row's keys are unnamed | At acquire a `keyword_rebuild` row with no rebuild job queued, running or paused enqueues one; units write rows only while `index.lexical` is on; keys `chunk_seq_bound`, `artifact_seq_bound`, `options`, `covered_upto` |
| SR-15 | should-fix | 02 STO-255, STO-097, acquire step 6 | The enqueues are not in step 6; no notice for unavailable lexical search | Add them to step 6; a notice `STO_KEYWORD_REBUILDING`, the keyword leg returning no rows with it |
| SR-16 | should-fix | 02 section 5, STO-108 | No allocation rule for `artifact_seq` | `artifact_seq_high` + 1, written back in the same transaction; the M1 migration seeds it; section 21 places the row at M1 |
| SR-17 | should-fix | 02 STO-143 | "checks the fence outside any write transaction" against STO-197's definition; "fenced" undefined for `recover_moved`; a `collect_orphans` in the same process could undo a purge in flight | The fence read of `corpus_meta`; `recover_moved` checks the fence and heartbeat rule first; a per-corpus purge mutex in the process |
| SR-18 | should-fix | 02 STO-197 | "before it deletes files" | "before it moves files aside" |
| SR-19 | should-fix | 02 STO-151 | `embedding_spaces` is visible, so every space operation needs a reason | The `space` row covers a space created, activated, reopened, aborted or deleted |
| SR-20 | should-fix | 02 STO-282 | Implies `collect_orphans` runs without a lease while it deletes content rows | It is a job under the lease; drop the skip clause |
| SR-21 | should-fix | 02 STO-279 against STO-111, STO-116 | `collect_tmp` deletes vector temporary files, even for a holder without `worker.lock` | `collect_tmp` skips `*.vec.*.tmp`; only `sweep_leftovers` removes them |
| SR-22 | should-fix | 02 section 21, 16 map | STO-061, STO-143, STO-195, STO-198, STO-253, STO-279, STO-281 (M0) now carry M1 parts | List them as arriving in parts, with each M1 part |
| SR-23 | should-fix | 02 STO-111 | STO-288's give-up also frees `worker.lock` | Every path that frees `worker.lock` first takes the file-write lock |
| SR-24 | should-fix | 01 section 8.1 | D-101's form truncates; D-109 says full hex; sort order unstated | Full 64 hex characters; pairs sorted by `input_id`, then `input_hash`, by code point |
| SR-25 | should-fix | 13 OPS-192 | Out of step with the move-aside purge | A file that cannot be moved keeps its row; a moved file that fails to delete waits for `recover_moved` and is counted as pending deletion |
| SR-26 | should-fix | 02 section 18 | `recover_moved` and `sweep_leftovers` are in no `Protocol` | Add to `OriginalsStore`, `Maintenance` and `VectorIndex` |
| SR-27 | should-fix | 02 open points, section 2 | Open point 17 before 16; `tmp/` description | Number order; `tmp/` also holds originals moved aside by a purge |
| SR-28 | note | 02 STO-281 item 5 | A holder without the lock leaves stale ids legitimately | Report them as awaiting `worker.lock` when `holds_os_lock` is 0 |
| SR-29 | note | 16 risk table | "STO-093 falls back to an external-content table" is stale | Say only `chunk_trgm` is external-content |
| SR-30 | note | 03 after section 8.3 | D-108's exit is only "an optional extra" | Name the HTML and XML fallbacks |

The reviewer could not run `git diff` (no shell) and so could not prove that nothing outside
the listed rows changed in substance; the coordinator checked the diff (below).

## Audit (coordinator, 2026-11-29)

All findings hold. The diff against 7c54e30 changes only the Task 1 rows, the D-107 to D-109
text, the three named consistency edits and `artifact_seq_high`. Every finding is accepted as
proposed, with two choices made: SR-5's short substring is refused by `trigram_search` (a
programming error its caller avoids by using the keyword search), and SR-20's skip clause of
`recover_moved` is dropped because `collect_orphans` always runs under the lease.

| Findings | Who fixes |
|---|---|
| SR-1 to SR-5, SR-7, SR-8, SR-10 to SR-24, SR-26 to SR-28 (specs 01, 02, 04) | the Task 1 `spec-writer`, resumed |
| SR-6 (specs 11, 13), SR-9 (15), SR-22 and SR-29 (16), SR-25 (13), SR-30 (03) | the coordinator |
| The P1 plan's tasks affected (8, 11, 15, 16, 18, 19, 20, 21, 22; phase map section 5) | the plan-fix agent, after the specs settle |

Then a short re-review of the changed text.
