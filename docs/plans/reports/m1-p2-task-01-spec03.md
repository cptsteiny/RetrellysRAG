# M1 P2 Task 1: spec 03 clarifications

File changed: `docs/specs/03-ingestion.md` (564 lines; status left `approved`). Header: Last
changed `2026-12-10 (CH-044)`; D-114 added to "Implements decisions". No requirement ID added,
removed or renumbered. Inputs: plan `docs/plans/2026-12-10-m1-p2-ingestion.md` (choices, Task 1),
plan review `docs/plans/reviews/m1-p2-plan-review.md`, D-037, D-075, D-076, D-077, D-114.

## Changes per item

| # | Where | Change |
|---|---|---|
| 1 | ING-251 | The re-embed list is enqueued inside the document's transaction: ids appended to this run's still-`queued` `embed` job of the space (parameters `space`, `reembed_chunk_ids`; cost class `free`), or a new job inserted, a new job once one holds 5,000 ids `[CAL]`. Chunks that only want a vector are found through the wanting set (STO-105); one `embed` job per space is enqueued at the end of the run when none is queued. `figure_describe` and eager higher-tier jobs stay after commit (choice 1, PR-21) |
| 2 | ING-274 | Record step evaluates expiry for every source the run visited, unchanged ones included, and runs the full pass when due; the daily pass is a job of kind `expiry_pass` that records the pass time and enqueues its successor with `not_before` one day `[CAL]` later; the lease holder enqueues it when due and none is queued, a hook installed by the server's start and `retrellys worker` (choice 11, PR-23) |
| 3 | ING-295 | Stage events go into the run report as `events`, one per stage per batch (documents recorded between two report flushes, every 50 `[CAL]` documents), with MST-110's applicable fields and per-document start and end times of the stage; also logged at debug (choice 12, PR-24) |
| 4 | ING-352, ING-094 | Added `ING_FILE_UNREADABLE` (retryable), `ING_SCAN_FAILED`, `ING_DOCUMENT_FAILED` (dead-lettered, run goes on, D-037; job fails after 25 `[CAL]` consecutive); ING-094 names `ING_SCAN_FAILED` (choice 13, PR-06) |
| 5 | ING-292, ING-063 | Transient failures (now naming the permission error and `ING_FILE_UNREADABLE`) are re-queued to the end of the run up to `ingest.retries`; ING-063's single re-queue uses the same mechanism (PR-40) |
| 6 | Section 4, after ING-046 | "Processing fingerprint" paragraph: D-114's byte form, the form of `toggles` and `options` (full key names, sorted, values in force after spec 12's merge, lists in configured order), every listed key present from M1 at its default while unregistered, and which settings enter through the other slots; a table of the `options` keys (D-114, PR-08) |
| 7 | Section 10.1 | `dateparser` (BSD-3-Clause) |
| 8 | ING-011, ING-019 | The fold is `str.casefold` after NFC; the collision rule covers any two names under one root mapping to one identifier, by folding or by NFC alone (so also `exact` roots); first in sorted order of the raw names wins (D-077, PR-18) |
| 9 | ING-015 | What `git ls-files --exclude-standard` applies (`.gitignore`, `.git/info/exclude`, global excludes; SEC-093 states the variables); the fallback matcher reads `.gitignore` and `.git/info/exclude`, not global excludes, with a `notices` entry (PR-13) |
| 10 | ING-017 | The data home and every corpus directory are always excluded from discovery (PR-29) |
| 11 | ING-093, section 7 `skip` row | Copy kept in the corpus directory's `tmp/` until the scan passes (deleted on a skip); the skip record holds hash, rule-set fingerprint and scan mode; consulted only while the mode is `skip`; any other outcome deletes it (PR-07) |
| 12 | ING-115 | `ingest.ocr.min_chars_per_page` is read by the base PDF parser and registered in M1 (PR-10) |
| 13 | Section 18, `document_remove` | The `job_id` is a job of kind `document_remove`, one unit per source (PR-17) |
| 14 | Section 21 | The M7 clauses of M1 requirements (ING-011, ING-016, ING-032, ING-043, ING-061, ING-045, ING-153, ING-181 source (3), ING-242, ING-292, ING-311, ING-334), and the later-M1-phase clauses (ING-271 with verification, P4; ING-311's callers, P5 and P6) (PR-11) |

## Open points

Added open point 4 (number 3 stays unused): `conflicts.scope_keys` (spec 08) changes the scope
hints ING-181 stores but is not an `ingest.*` key and is outside `options`. Owner to choose: add
it to `options`, or re-extract scope hints on its change by another route.

## Points for the coordinator

- SEC-093 (spec 15) still says `git` runs with the scrubbed environment of SEC-090, which has
  no `HOME`, `USERPROFILE` or `XDG_CONFIG_HOME`, so git reads no global configuration. ING-015
  now defers to SEC-093 for the variables; spec 15 has to state them for ING-015 to hold.
- Every key in `options`, including the M7 `ingest.ocr.engine` and `.min_confidence`, is in the
  fingerprint from M1 at its default, so registering it in M7 stales nothing. Adding a key to the
  table later changes every fingerprint and marks every version `stale_processing`.
- `options` is corpus-wide, so a PDF setting change marks non-PDF versions stale too. That is
  what D-114 says.

## Checks

| Command | Result |
|---|---|
| `uv run python tools/spec_check.py` | exit 0 (no duplicates, no undefined, 0 range problems) |
| `uv run python tools/doc_check.py decisions` | exit 0 |
| `uv run python tools/doc_check.py open-items` | exit 0 |
| `uv run pytest -q --suite docs --suite config --suite pipeline` | exit 1: 947 passed, 1 failed, `test_m0_order_of_work__RDM_210` (the P2 plan's status is "Draft, in plan review"; not from spec 03). An earlier run also failed `test_m1_phase_map_gives_every_m1_id_one_phase__RDM_203` on `DAT-040 is in no phase`, from the concurrent spec 01 edit; it passed on the last run |

## Proposed CH row

| CH | Date | Files | Change | Why |
|---|---|---|---|---|
| CH-044 | 2026-12-10 | `docs/specs/03-ingestion.md` | The P2 clarifications. ING-251: the re-embed list is enqueued inside the document transaction, added to the run's queued `embed` job for the space (`space`, `reembed_chunk_ids`, `free`, new job at 5,000 ids); wanting-only chunks are covered by one end-of-run `embed` per space. ING-274: the daily pass is the job `expiry_pass`, enqueued by the lease holder's hook (server start, `retrellys worker`); a run evaluates expiry for every visited source. ING-295: stage events go to the run report per batch of 50 with per-document stage times. ING-352: `ING_FILE_UNREADABLE`, `ING_SCAN_FAILED`, `ING_DOCUMENT_FAILED` (25 consecutive fail the job). ING-292, ING-063: transient retries re-queue to the end of the run. Section 4: D-114's byte form of the processing fingerprint and the list of `options` keys. Section 10.1: `dateparser` (BSD-3-Clause). ING-011: fold is `str.casefold` after NFC; ING-019: NFC collisions under any root. ING-015: what git and the fallback matcher apply. ING-017: data home and corpus directories always excluded. ING-093: skip record with mode, consulted only in `skip`; the copy stays in `tmp/` until the scan passes. ING-115: key registered in M1. `document_remove` returns a `document_remove` job. Section 21: the M7 clauses and later-phase clauses of M1 requirements. Open point 4 added (`conflicts.scope_keys` outside the fingerprint) | D-114; plan `2026-12-10-m1-p2-ingestion.md` choices 1, 11, 12, 13; plan review `m1-p2-plan-review.md` PR-06, PR-07, PR-08, PR-10, PR-11, PR-13, PR-17, PR-18, PR-21, PR-23, PR-24, PR-29, PR-40 |
