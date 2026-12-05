# M1 P1 end-of-phase spec clarification: review fixes

Fixes to the spec-review findings on the uncommitted end-of-P1 clarifications (change lists:
`m1-p1-spec-clarification-02.md`, `-04.md`, `-01-12.md`), plus R10-N5 sent by the coordinator.
No decision in the decision log changes. No requirement ID is added, renumbered or withdrawn.
Files edited: `docs/specs/00`, `01`, `02`, `03`, `04`, `05`, `12`, `16` (Last changed 2026-12-04
on each).

## Must fix

| Finding | File and place | Change |
|---|---|---|
| M1 | 01, section 2.3 `index_header` row | Not part of the identity; takes the value of the latest commit or reprocess that places the chunk; the one field of a stored chunk a later commit or reprocess changes in place (section 9, step 1; spec 04, 2.4) |
| M1 | 01, section 9 intro and step 1 | A kept chunk keeps its embeddings and index rows unless its header changed. Step 1: a kept chunk whose incoming `index_header` differs gets it written in place and, when it stays indexed, is passed to the indexing entry point in `changed` (TIR-025, TIR-063); a reprocess does the same |
| M1 | 01, section 9 step 6 | A `context_prefix` leaving `valid` with its support chunk still indexed passes that chunk in `changed` in this transaction (TIR-125) |
| M1 | 04, 2.4 paragraph; 02, STO-093 and `chunks` row | Citations now read "spec 01, section 2.3 and section 9, step 1" (04 and STO-093); the `chunks` row cites spec 01, section 2.3 and STO-093 |
| M2 | 03, ING-250 | Adds "and in `changed` each kept chunk whose incoming index header differs from the stored one (spec 04, section 2.4)" |
| M2 | 03, ING-251 | `embed` is enqueued also for the re-embed list (`IndexDelta.reembed`, TIR-063), once per space TIR-063 names |
| M3 | 02, `embeddings` row | `orphaned_at` "null while the chunk is indexed, except after a refused re-embed, STO-109" |
| M3 | 02, STO-109 | `add` replaces any row the space holds for the id, orphan or not, with a new `embedding_id` (an orphan is never revived), as `_insert` in `storage/embeddings.py` does. The refused case: the orphaned row's file row is tombstoned afterwards (STO-115); it stays reusable by hash for the grace period or until the id is embedded again. Test sentences for the refused re-embed and the later valid `add` |
| M4 | 04, 7.1 "Afterwards" row | The lease holder rewrites the keyword row and lists the re-embed: in the transaction that writes the prefix when the holder writes it, else in the owning `prefix` job's follow-on step; never in the accepting transaction (STO-053, STO-169) |
| M4 | 04, TIR-125 | Rewritten: (a) holder-made changes (propagation, the holder's `prefix` job) in that transaction; (b) a delegated acceptance writes only what STO-169 lists and does not widen STO-053; the keyword-row rewrite, re-embed listing and tombstoning of the replaced prefix are the owning job's follow-on step (MOD-020), a fenced unit. How the holder learns: the item's `accepted` state is the mark; at each unit the owning job takes accepted items with no `follow:<item_id>` checkpoint, applies them, enqueues `embed` after commit, and reaches no final state while one remains. The window: rebuild units or the embed job use the prefixes then `valid`; with two valid prefixes, the earlier `generated_at` wins. Second test sentence for a non-holder acceptance |
| M4 | 04, 2.4 table row and paragraph; 2.5 intro; TIR-063; TIR-027 line 3 | Aligned with TIR-125 (holder's transaction or follow-on step; the tie rule for two valid prefixes) |
| M4 | 02, STO-093 | The prefix sentence names the holder's transaction or the follow-on step after an acceptance; the accepting transaction does not touch the chunk's row, so STO-053 is unchanged |
| M4 | 02, STO-169 | The steps using accepted outputs include, for a `context_prefix`, the chunk's keyword-row rewrite and the tombstoning of the replaced prefix (TIR-125) |
| M4 | 04, open point 12 | Its first option now runs in the holder's transaction (the follow-on step for an accepted item), not in the accepting transaction |
| M4 | 04, open point 14 (new) | How the owning delegated job is claimed again soon after an acceptance is spec 09's delegated-job lifecycle; M4 planning with spec 09 |

## Should fix

| Finding | File and place | Change |
|---|---|---|
| S1 | 02, STO-093 | The re-embed listing happens "when `index.dense` is on" (TIR-025) |
| S2 | 04, open point 13; 02, open point 19 and STO-093 | Spec 04's point carries the candidate fixes (resume carries the ids; enqueue inside the commit; a storage table) and its owner (M1 P2 planning; FB-13 for code comments). Spec 02's is a one-line pointer; STO-093 cites spec 04, open point 13 |
| S3 | 16, row TIR 021-070 M1 | Parts add "TIR-063, the re-embed job for a `building` space is M3" |
| S4 (a) | 02, STO-288 | The message names the first of the main file, its `-wal` and its `-shm` the process cannot write; when all three can be written or are absent, the directory if not writable, otherwise the main file |
| S4 (b) | 02, STO-288 tests | A handler's write that meets `SQLITE_READONLY` fails its job with no retry; a runner job change (a finish) stays `running` and is written at the first tick after the file is writable |
| S4 (c) | 02, STO-288 | A process that found the registry read-only at open does not write it and answers `STO_REGISTRY_READONLY` until it opens it again (STO-034). The requirement and the test reopen the registry after it is made writable |
| S5 | 02, section 12 "Busy jobs" | Test labelled "(STO-191, STO-055)"; the limit "accepted by the coordinator at review R7 on 2026-12-04, RF10c-F1, pending the owner's question in open point 20"; the idle sentence split in two |
| S6 | 02, section 18 `VectorIndex`; section 21 M1 row | `build_beside`, `activate_space`, `reopen_space`, `abort_build` marked "Later (M3)"; the M1 row also leaves out `reopen_space` |
| S7 | 04, TIR-055 | "the L2-normalized query vector" |
| S7 | 00, MST-062 | A kept chunk's embeddings are replaced only when its index text changes (spec 04, TIR-063) |
| S7 | 05, QRY-064 (d) and artifact sentence; 7.1 intro and `top_dense`, `dense_gap`, `dense_spread` rows | "Dense score": the dot product of TIR-055, equal to cosine up to float16 rounding (STO-100). The `requery` and semantic-cache cosines are between query vectors and stay as they are |
| S8 | 02, section 6 bm25 drift paragraph | `[LIT]` dropped; the figures are cited as an observation from one M1 P1 test (Task 21 report), not a threshold |
| S9 | 12, CFG-251 | Step 4's sub-order stated (class, scope, then layer: barred prefix of CFG-036, then allowed layers). The shared corpus-layer check makes step 2, the assignment answer, step 3, the layer part of step 4 and step 5; it does not make class and scope, which the writer (the `config` tool, M1 phase P6) makes before calling it for a key that is not fixed, not an assignment key and in the registry |

## Coordinator's added item

| Finding | File and place | Change |
|---|---|---|
| R10-N5 | 02, STO-282 | `collect_orphans` deletes the corpus's own temporary files that `collect_tmp` would delete (its `tmp/`, the `*.tmp` of its `vectors/` and `vectors/ann/`, same age rule and skips); the data home's `tmp/` and other corpora's files stay with `collect_tmp` at each lease start |
| R10-N5 | 02, STO-279 | "It is the part of STO-282 that M0 needs ..., and STO-282 calls it" replaced by: it runs at every lease start; STO-282 applies its rules to one corpus's own files only |

## Code that no longer matches (not edited; code was out of scope)

1. STO-288 (a): `readonly_file_label` in `src/retrellysrag/storage/sqlite.py` names a read-only
   `-wal` or `-shm` first, then the main file, and never the directory. The spec now orders main,
   `-wal`, `-shm`, then the directory, then the main file, as the review asked. Either the code
   follows, or the order is put back to the code's.
2. CFG-251: `check_corpus_write` in `src/retrellysrag/config/corpus_layer.py` parses the JSON
   value (step 5) before `KeyRegistry.validate` checks the allowed layers (step 4). For the
   `config` tool the writer's scope check refuses a key with no corpus layer first, so its order
   holds; a direct caller with text that is not JSON and a key with no corpus layer gets
   `CFG_VALUE_INVALID` where the spec says `CFG_KEY_NOT_WRITABLE`. Small code fix: check the
   layers before the parse.
3. TIR-125 (M4) is not built yet; no code change follows from it now.

## Re-review fixes

| Finding | File and place | Change |
|---|---|---|
| 1 (must, coordinator's decision) | 04, TIR-125 | "Reaches no final state while such an item remains" narrowed: the owning job does not succeed while such an item remains, but a cancel (STO-164) or a failure, including the crash limit (STO-166), still ends it; what becomes of those items is open point 14 |
| 1 | 04, open point 14 | Rewritten with owner M4 planning (with spec 09) and three questions: (a) scheduling of the owning job after an acceptance; (b) accepted items with no `follow:<item_id>` checkpoint when the job is cancelled or fails; (c) whether an item can be accepted after its job is final. Options for (b) and (c): the cancel or failure runs the pending follow-on units in the same fenced write; acceptance refused once the job is final; the next lease start or the next `prefix` job applies them |
| 2 | 04, TIR-125 case (a) | A prefix the holder writes tombstones the prefix it replaces (DAT-165) in the same transaction, so only case (b) can leave more than one `valid` prefix |
| 3 | 01, DAT-165 | For a `context_prefix` accepted from a work item, the old prefix is tombstoned in the owning job's follow-on step, not in the accepting transaction (TIR-125) |
| 3 | 01, section 9 step 6 | The keyword row "is rebuilt in this transaction from the prefix that stays `valid`, if any" replaces "loses the prefix line" |
| 4 | 04, TIR-125 and TIR-027 line 3 | Tie rule: with more than one `valid` prefix, the one with the earliest `generated_at`, then the lowest `artifact_id` (replaces "the earlier `generated_at`" of the first round) |
| 5 | 04, open point 13 | Names the follow-on step's after-commit `embed` enqueue (TIR-125, M4) as a second source of the same crash window |
| 6 | 02, STO-169 | Accepting writes "its keyword row when its kind has one (STO-096; a `context_prefix` has none)" |
| 7 | 04, open point 14 (a) | Requeue from the accepting transaction is now an option that would need STO-053 to name that write, not a write STO-053 already allows |
