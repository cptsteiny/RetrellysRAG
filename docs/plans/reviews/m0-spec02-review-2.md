# Second-pass review of the spec 02 revision (specs 02, 12, 13, 16)

Reviewer: `spec-reviewer` (Sonnet, high), 2026-11-21; saved by the coordinator.
Verdict: **not ready, 5 must-fix.** M1 to M6 of the first review are fixed as worded;
S1 to S15 applied (S11 through STO-341 to STO-343, with the gaps below).

## Must fix

| # | Where | Problem | Fix |
|---|---|---|---|
| A1 | Section 21, section numbering | STO-341 to STO-343 are in no milestone row; `### 19.1` sits after section 20 | Add "follow-ups from the M0 review (STO-341 to STO-343)" to the M1 row; move the subsection into place; name them in spec 16's M1 "Delivers" for spec 02 |
| A2 | Section 20 cross-key rule | No ID, no test | New `STO-199` (M0): "`data.worker.lapse_s` is at least 3 `[CAL]` times `data.worker.heartbeat_s`, checked on the effective values; a write that breaks it is refused with `CFG_VALUE_INVALID`." Test: each key written alone so the rule breaks is refused; a valid pair is accepted. Cite from CFG-103; add to the M0 row |
| A3 | Spec 12 CFG-103 vs CFG-110, CFG-350 | "a layer that breaks it is refused" contradicts load rules, which never refuse | "A write that would break it is refused with `CFG_VALUE_INVALID`. At load, when the effective pair breaks it, the values of both keys from the highest layer that sets either are ignored with `CFG_KEY_IGNORED`, reason `invalid_value`, and the layer below supplies them." |
| A4 | Spec 13 OPS-168 import step 7; STO-197 | Import `replace` reuses only OPS-161 steps 5 to 10, so it never takes the lease and has no generation for the fence, yet step 9 releases the lease | "Steps 4 to 10 of OPS-161 apply to import `replace`, with the extracted bundle as the source"; STO-197 to match |
| A5 | STO-111, acquire step 6 | A crash between the counter writes leaves `seq` odd for good; every reader falls back to SQLite on every search | "At lease start a vector file whose `seq` is odd is rebuilt (STO-113)." Test: kill the writer between the writes; the next holder rebuilds and the reader returns to the file |

## Should fix

| # | Where | Fix |
|---|---|---|
| B1 | STO-342 | Add `worker_leases.released_at` to section 3 (M1, STO-342), to Release and acquire step 4, and its migration to the M1 row |
| B2 | STO-196 first test | "(or resumes it until it frees the lock, STO-195)" instead of "M1" |
| B3 | STO-343 | "do not delete, overwrite or append to a file a successor references" (drop "or bound") |
| B4 | STO-341 | Record the Windows first-open failure and its length in `m0-platform-measurements.md`; state the budget (STO-140's or its own `[CAL]`); test "succeeds within N s" |
| B5 | STO-164, STO-166 | `pause_reason` is cleared with `control` when a request is dropped, by resume and by any final state; only `paused` jobs count by reason |
| B6 | STO-161, STO-163 | Order: try a slot without waiting; with none set `:skip_cpu_heavy = 1`; claim; free the slot if the job is not `cpu-heavy`; an empty `:handled_kinds` claims nothing |
| B7 | STO-013 | Components compared without regard to case |
| B8 | Heartbeat paragraph | Refer to STO-195: the heartbeat thread sets a flag; the runner thread rolls back, releases and frees the lock before its next write |
| B9 | Spec 16 M1 | Name STO-341 to STO-343 in spec 02's M1 "Delivers" (with A1) |

## Checks that passed

Thresholds marked; no placeholders; decisions D-029, D-050, D-058, D-062, D-070,
D-101 to D-103 agree; spec 16's map consistent; spec 13 edits as specified.
