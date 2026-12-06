# M1 lessons and carry-forward

What each phase of M1 (Tier 1 end to end) taught, one section per phase. Read with every
`docs/plans/m*-lessons.md`. The evidence lives in the review files
`docs/plans/reviews/m1-*.md` and the agent reports `docs/plans/reports/m1-*.md`; the
collation of P1 is `docs/plans/reports/m1-p1-lessons-draft.md`.

## P1 Storage and records

### What went wrong, and the rule that now prevents it

| Pattern (evidence) | Rule now in force | Where |
|---|---|---|
| Review fixes broke something else: re-reviews of fix batches found six new must-fix findings (FB1-F1, RF10-F1, RF10b-F1, RF10c-F1, FB13b-F2, FB13b-F3); R7 took four rounds and ended in D-110. Sharpens M0's check-then-act row | Two rounds, then stop: after a second fix round fails on one mechanism, write down its invariant and every case it must hold, then fix against that list or bring it to the owner. A review fix lists every other caller it touches and the test of each | `start-milestone` section 5 step 4; `implementer.md` step 6 |
| Errors still took the wrong class where a rule said "everything else is X" (R1-F1, R2-F1, R4-F1, FB4-F1, R11-F2, R5-F1, R5-F2, FB3-F1, FB13b-F2); FB-7's allow-list closed R4. Sharpens M0's error-class row | Classifiers map by an allow-list; each class is tested with a real library error; an unknown error is not swallowed | `.claude/rules/python.md` |
| Guards survived their own removal (R11-F1, R12-F1, R4-F2, R4-F3, R4-F6, FB1-F3, R9-F3, R9-F8, R6-F5); a red run that failed only with `TypeError` was taken as proof. Sharpens M0's "tests passed with the requirement broken" row | Each guard has a test that fails when it alone is removed; a signature-only red run does not count; the report carries a guard, test and mutant table | `.claude/rules/testing.md`; `implementer.md` Report |
| About 50 weak and 3 vanity tests counted as coverage; STO-001's test never rebuilds a vector file (test audit) | Placed in I1: planted-fault rule and the audit's fixes | I1 Tasks 10, 11, 13, 15 |
| Timing bounds measured from platform-controlled steps, widened past the spec (FB13b-F3), or assumed an order the protocol does not give (STO-163, fb-11-ci, R10, R8-F1). Sharpens M0's platform row | Measure from the event the spec names; a widened bound still fails a mutant that breaks the spec's bound; no assumed winner, no early protocol state | `.claude/rules/testing.md` |
| Failures seen only in CI stayed open across runs until reproduced under load or an injected delay (STO-343 macOS, STO-163, STO-193, R10) | Reproduce a CI-only failure before calling it fixed, or add diagnostics and keep it open in the kickoff | `.claude/rules/testing.md` |
| CI found a Windows product defect (a busy pass counted as idle, FB-10); CI then stopped on billing, macOS 71 % and doc-only pushes 47 % of minutes | Placed in I1 (D-112): path filters, cancellation, time limits; check 7 runs on the public repository | I1 Tasks 14, 16 |
| The suite grew to 1,809 items and 10.5 min serial; fixed sleeps prove negatives in about 25 places | Placed in I1 (D-112, D-113): parallel suites, tick-counted negatives, the timing scan | I1 Tasks 6 to 9, 12, 15 |
| Contract suites left out obligations the protocol states (R4-F5, R6-F1, R1-F3, R8-F8, FB3-F2) | A contract suite covers every obligation the protocol states, for every backend | `.claude/rules/python.md` |
| `INSERT OR REPLACE` and `UPDATE OR REPLACE` bypassed guard triggers (R1-F4, FB13a-N2) | No REPLACE or upsert on a table with guard triggers; the triggers refuse that path, tested | `.claude/rules/python.md` |
| Stored derived values went stale when their input changed in place (R9-F1, R9-F2, R9-F3, R1-F5, R6-F3, R3-F5, FB13a-N1) | A plan names the task that refreshes each derived value on every change of its input; audits recompute from the source | `.claude/agents/plan-reviewer.md` ("Derived data") |
| About ten findings were handed to later tasks at dispatch; one was met only in part (R1-F4, FB13a-N2) | The report answers each handed-over item with how it was met and its test | `implementer.md` Report |
| A fix batch in flight blocked a wave task (Task 21 shipped a patch file beside FB-10); whole-suite runs failed on other agents' half-written files. Sharpens M0's parallel-agents row | A fix batch owns its files like a wave task | `start-milestone` section 5 step 1 |
| A reviewer's probe directory was collected by another agent's whole-suite run; under I1's suite table it would fail collection for everyone | `tests/_review_*` is never collected by a plain run (CH-014) | I1 Task 7 |
| A local user path reached a committed review file (corrected in CH-012) | Agents write paths relative to the repository; I1's publishable-tree scan checks it | `code-reviewer.md`, `implementer.md`; I1 Task 2 |

Dropped for having no target: raw SQL from `ingest` (R9-F7, already covered by
`python.md`); lease liveness, wall-clock busy hold and relocation repair (FB6-N1, RF10-N2,
RF14-N1, placed as product work); the end-of-phase spec clarification pass and the plan
review (both worked as designed); owner corrections already applied (CH-001, CH-002,
CH-011); session limits (no new evidence).

### Process facts

- P1: 91 requirements, Tasks 1 to 24 plus STO-347; 12 review units, 14 fix batches; fix
  rounds per unit from 1 (R5, R6, R10) to 4 (R3, R7). Concurrency and error-class units took
  three or four rounds, contained units one.
- Suite at P1's end: 1,809 items, 10 min 26 s serial on Python 3.13 (about 21 min for both
  versions); `tests/storage` takes 96 % of it. M0's end: 1,116 tests, about 3 min.
- CI before billing stopped it: 52 runs, about 5,640 billed minutes (macOS 71 %); CI-only
  failures were one product defect and five test races.
