# Third-pass check of the spec 02 revision

Reviewer: `spec-reviewer` (Sonnet, high), 2026-11-21; saved by the coordinator.
A1 to A5 and B1 to B9 of the second pass are applied correctly; no placeholders,
thresholds marked, decisions agree. Found and fixed by the coordinator (2026-11-21,
wording within the approved design):

| # | Where | Problem | Fix applied |
|---|---|---|---|
| Must | Spec 13 OPS-168 | "Steps 4 to 10 of OPS-161" collided with import's own migrate, epoch and check steps | Only OPS-161 step 4 and steps 9, 10 apply; import's steps 4 to 6 and 8 replace OPS-161 steps 5 to 8 and 11, OPS-139 sets the epoch; the fence as OPS-163 says (now worded for restore and import) |
| Should 1 | STO-163 | Slot taken "before claiming a `cpu-heavy` job", but the class is known only after the claim | Before each claim try a slot without waiting; keep it only if the claimed job is `cpu-heavy` |
| Should 2 | Acquire step 5 vs STO-342 | A released row has a null heartbeat | From M1, a null-holder row counts as lapsed when `released_at` is older than the lapse time |
| Should 3 | STO-199 test | Which write path | Through spec 12's file write path (M0) |
| Should 4 | STO-111 | "queued at STO-190 step 6" read two ways | Acquire step 6 queues the rebuild; readers use SQLite until it finishes |
