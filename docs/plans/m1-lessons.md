# M1 lessons and carry-forward

What each phase of M1 (Tier 1 end to end) taught, one section per phase. Read with every
`docs/plans/m*-lessons.md`. The evidence lives in the review files
`docs/plans/reviews/m1-*.md` and the agent reports `docs/plans/reports/m1-*.md`; the
collations are `docs/plans/reports/m1-p1-lessons-draft.md` and
`docs/plans/reports/m1-i1-lessons-draft.md`.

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

## I1 Test and CI foundation

### What went wrong, and the rule that now prevents it

| Pattern (evidence) | Rule now in force | Where |
|---|---|---|
| Loaded hosted Windows runners broke wall-clock bounds across worker passes, heartbeats and writes: two STO-347 lower bounds short by one timer tick (C1 run, `65e0666`); the STO-342 stamp and the STO-191 yield bound (before C3, `0eb75cc`, `81909a4`); the STO-288 backoff gap of 3.42 s against 2.75 polls (run 48483289713); a sweep found four siblings (STO-343, STO-194, STO-055, STO-163; `2c7ee2b`, `docs/plans/reports/m1-i1-task-16-pass-bounds.md`). Sharpens P1's timing row | An upper bound over an interval that holds a worker pass, a heartbeat or a database write is counted in passes, not seconds: no whole pass starts after the deadline and ends before the event (a pass spy, or `worker_entry --pass-log` for a child). A lower bound in seconds allows one Windows timer tick | `.claude/rules/testing.md`, "Timing and processes" |
| Tests assumed one schedule where the spec allows several: run 1 alone reached the STO-347 cap under load (run 48482078613, `41bf295`); the busy hold ended before the idle exit, which R7-F2 allows (run 48495575713, `4f2b575`); a warning count took records of other loggers (STO-153/155, `0eb75cc`). Sharpens P1's timing row ("no assumed winner") | Accept every outcome the spec allows and assert the rule, not one schedule; a count of log records reads only the logger the spec names | `.claude/rules/testing.md`, "Timing and processes" |
| Every Windows CI-only failure was reproduced locally with injected delays before its fix (slow passes in `_Runner._step`, a slow write inside `_beat`); the pass-bounds fix then swept its class. Confirms and sharpens P1's CI-only row | Inject the delay in `src/` in a scratch worktree; the fixed test fails under the injection before the fix and passes after, and the spec's mutant still fails. Then search the tree for the same form and convert each sibling or keep it with a reason | `.claude/rules/testing.md`, "Timing and processes" |
| The lease kit suspended a stalled owner inside its heartbeat's registry write, so the successor's takeover waited out the busy budget (run 48474251627, `0a84fc9`, `docs/plans/reports/m1-i1-task-16-win-busy.md`). U3bB-F1 had fixed the same race in `test_worker.py`'s helper only | Suspend a child only outside a database write (`suspend_outside_writes` in `tests/support/procs.py`). A race fixed in one test helper is searched for and fixed in every helper of the same form | `.claude/rules/testing.md`, "Lease kit"; `implementer.md` step 6 |
| Windows traps new in I1: `psutil` read a suspended tree as `[True, False]` stopped (run 48479552714, `901db0a`); deleting a vector file still mapped by the cache failed with WinError 32 (C1 run, `65e0666`); timer resolution (row 1). Sharpens M0's platform row | Three trap rows: `psutil` status, a mapped file on delete, the timer tick | `.claude/rules/testing.md`, "Three systems" |
| The CI budget step (RDM-224) failed in four runs on unmarked tests that were fast locally: 3 tests (run 48460717496), 2 at 2.04 and 2.14 s (runs 48473558283, 48474251627), the whole-tree publishable scan at 2.35 s after new patterns (run 48494276395, `2bf4cc1`). Every unmarked test at 1.5 s or more on CI starts a child process (`6c4226a`); U3a-F6 found three lease tests at 2 s on a fast machine | A test that starts a child pytest, server or worker process is marked `slow` whatever its local time; an unmarked test over 1 s locally counts as over budget. A pattern added to a whole-tree scan is timed before the push | `.claude/rules/testing.md`, "Markers"; `implementer.md` step 3; `code-reviewer.md` "Test cost" |
| Module state leaked between tests on one worker: the MST-061 test left the process-wide `uuid7` clock in the year 2096, so DAT-077's ledger order flaked under `-n 8` depending on what the worker ran before (`docs/plans/reports/m1-i1-task-13.md`; the first restore test depended on worker and order, U4b-F5) | Module-level state (a clock, a cache, a counter) changes only through `monkeypatch`, and the test that changes it asserts it is restored | `.claude/rules/testing.md`, "No process-wide state"; `code-reviewer.md` "Test cost" |
| Merged, deleted or rewritten tests lost a clause: the merged step-5 test no longer showed a lockless holder outlasting one lapse (U3a-F1); deletions removed the wire check of an internal error, the engine's validation order and the argument half of CFG-055 (U4b-F1 to F3); the PLG-313 store seam's only test, and no test ever applied the SEC-300 deny list (Task 13 follow-up). Sharpens P1's guards row | Before merging or deleting a test, list each clause it asserts; each clause keeps a test and a planted fault, and the old test, taken from git, is run against that fault | `.claude/rules/testing.md`, "Test first, and prove it"; `code-reviewer.md` "Test value" |
| Reports said what was not so: about 75 planted faults recorded "not run" and one recorded from lost notes (Task 13, follow-up `c23ed37`); a wrong twice-interval claim (U3a-F3); deferrals and timings misstated (U4a-F3, U4a-F4); "no audit item left" with four left and test names that do not exist (U4b-F4, U4b-F8). Sharpens P1's handed-over-items row | Each planted-fault row gives the fault, the command and the result; "not run" is not a record. Write the report, then check every test name, count and "none left" in it against the tree | `implementer.md` Report; `code-reviewer.md` "Test value" |
| Records quoting private path forms failed the publishable scan: the FB-U1 report (FB-U1-R1: the tree failed its own RDM-226 test; the report's pass count predated the report) and U1's third-round re-review (a real uid and literal probes, corrected). Sharpens P1's local-path row | Quote a path form with placeholders (`<user>`, `<dir>`, `<uid>`) or describe it in words; run `tests/docs/test_publishable.py` after the last file is written | `implementer.md`, `code-reviewer.md` constraints |
| Guard scans took rounds again: the publishable scan needed three fix rounds, each finding forms the last missed (U1-F1 to F7, FB-U1-R2, R3, FB-U1b-R1, FB-U1b-R-F2); the timing scan saw no file under a dot-directory checkout and passed several literal forms (U3a-F4, F5, F7). Sharpens M0's guard-scan row | The guard-scan paragraph names the timing scan (RDM-224) and the publishable scan (RDM-226). A scan walks paths relative to the repository root, lists its known limits in its docstring with a test for each, and plants each new form | `.claude/rules/testing.md`, "Guard scans are heuristics" |
| Task 1's removals landed in Task 3's commit through the shared index (U1-N3). Sharpens M0's parallel-agents row | The coordinator commits each task by path (`git commit -- <paths>`), never what happens to be staged | `start-milestone` section 5 step 2 |
| Task 5's setting values and the `.claude/settings.json` review sat in no file until the completion reconciliation found them OPEN (`docs/plans/reports/m1-i1-completion-reconciliation.md`) | A task the coordinator or the owner does itself gets a report file like an agent's, with the values it read back | `start-milestone` section 5 step 1 |

Dropped for having no target: the documents-only CI job missing the `config` and `pipeline`
suites (U5-F1, PR-30) and a close or check-in on a commit `ci.yml` skipped (U5-F3, U5-F7),
already in `testing.md`, RDM-225 (2), `close-phase` check 4 and `start-milestone` step 6
(CH-034 to CH-037); the plan review's 14 must-fix findings (tool behaviour assumed, publication
steps), caught before any code as designed; the history rewrite and publication (rewrite check:
0 must-fix); U2's pytest-hook findings, specific to Task 7's harness and fixed once; accepted
cost items (`LeaseEnv` on `create_corpus`, `SLOT_POLL_S`, U3b audit); an agent stopped at a
usage limit (M0's session row covers it); the product limit that a process stopped inside its
heartbeat write blocks every registry write (the open-question sweep's, spec 02); the watch on
`tests/storage/test_multiprocess.py:68` (kickoff); owner corrections (none recorded in I1).

### Process facts

- I1: 16 tasks in 8 waves, check-ins C1 to C4; 7 review units, 8 fix batches by sub-agent plus
  direct fixes. Rounds per unit: U1 3 (FB-U1, FB-U1b against a written invariant, FB-U1b-R; the
  third re-review found 2 minor, so "two rounds, then stop" held); U2, U3a, U3b, U4b, U5 1 each,
  with re-review findings fixed directly; U4a 0 (fixed directly). Plan review: 14 must-fix, 23
  should-fix, then 1 new must-fix (RR-01), all fixed before approval. U5 also needed a spec
  review of RDM-225 (2) (1 must-fix, CH-037).
- Suite time: P1's end 1,809 items, 10 min 26 s serial on 3.13. Task 6 baseline 1,939 tests,
  635 s serial, 91 s at 12 workers. I1's end (`623aa9a`): 2,136 passed in 75 s (3.13) and 71 s
  (3.12) on 8 workers, plus the serial pass, 7 tests in about 5 s, on each: about 8 times faster
  with 18 % more tests.
- CI job times: first public run (`5ba8b15`) Linux 10 to 10.5 min, macOS 12.5 to 13 min, Windows
  16 min; on `f9e7f5f` Linux 2 min 13 s to 2 min 49 s, macOS 2 min 1 s to 4 min, Windows 4 min
  47 s to 6 min 17 s (2,099 tests; Windows 2,093 and 6 allowed skips; serial pass 8). Budget step
  on Linux 3.13: 0 unmarked over 2.0 s, wall 114.6 to 135.8 s on `f9e7f5f` and 116.0 s on the
  last run (48496941947), against the 300 s limit.
- Three green in a row: counted from `7716c82`; 11 runs to the third green on `f9e7f5f`, 5 of
  them failed (6 failed runs from the first Task 16 run). After C4 two more failed before the
  green run on `1ba5cf2`.
- CI-only failures in I1, all test-side, no product defect: the budget step 4 runs; Windows
  wall-clock bounds and single-schedule assumptions 7 tests (C1 2, before C3 3, Task 16 3,
  counting STO-153/155 with them); the kit's suspend inside a write 1; `psutil` status 1;
  a mapped file deleted on Windows 1. Each Windows failure was reproduced locally before its fix.
