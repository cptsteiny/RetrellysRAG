# M1 I1 lessons: collation draft

Scope: phase I1 (test and CI foundation) of M1, from the commit after P1's close (`8f4d02a`,
Task 3) to C4 (`81dbefe`). Input to `close-phase` step 2: the section below goes into the M1
lessons file as `## I1 Test and CI foundation`, and "Changes to apply" lists the edits to the
targets.

Sources read: `CLAUDE.md`; `.claude/rules/testing.md`, `python.md`, `plans.md`; every
`docs/plans/m*-lessons.md`; the I1 plan `docs/plans/2026-12-06-m1-i1-test-ci-foundation.md`;
the kickoff `docs/prompts/kickoff-m1-tier1-end-to-end.md` (I1 state cell); review files
`docs/plans/reviews/m1-i1-*.md` with their audits; reports `docs/plans/reports/m1-i1-*.md` and
`docs/plans/reports/i1-parallel-baseline.md` ("At Task 16"); `docs/changes.md` CH-017 to CH-038;
`git log` for "M1 I1"; `.claude/agents/*.md`; `.claude/skills/*/SKILL.md`.

## I1 Test and CI foundation

### What went wrong, and the rule that now prevents it

| Pattern (evidence) | Rule now in force | Where |
|---|---|---|
| Loaded hosted Windows runners broke wall-clock bounds across worker passes, heartbeats and writes: two STO-347 lower bounds short by one timer tick (C1 run, `65e0666`); the STO-342 stamp and the STO-191 yield bound (before C3, `0eb75cc`, `81909a4`); the STO-288 backoff gap of 3.42 s against 2.75 polls (run 48483289713); a sweep found four siblings (STO-343, STO-194, STO-055, STO-163; `2c7ee2b`, `docs/plans/reports/m1-i1-task-16-pass-bounds.md`). Sharpens P1's timing row | An upper bound over an interval that holds a worker pass, a heartbeat or a database write is counted in passes, not seconds: no whole pass starts after the deadline and ends before the event (a pass spy, or `worker_entry --pass-log` for a child). A lower bound in seconds allows one Windows timer tick | `.claude/rules/testing.md`, "Timing and processes" |
| Tests assumed one schedule where the spec allows several: run 1 alone reached the STO-347 cap under load (run 48482078613, `41bf295`); the busy hold ended before the idle exit, which R7-F2 allows (run 48495575713, `4f2b575`); a warning count took records of other loggers (STO-153/155, `0eb75cc`). Sharpens P1's timing row ("no assumed winner") | Accept every outcome the spec allows and assert the rule, not one schedule; a count of log records reads only the logger the spec names | `.claude/rules/testing.md`, "Timing and processes" |
| Every Windows CI-only failure was reproduced locally with injected delays before its fix (slow passes in `_Runner._step`, a slow write inside `_beat`); the pass-bounds fix then swept its class. Confirms and sharpens P1's CI-only row | Inject the delay in `src/` in a scratch worktree; the fixed test fails under the injection before the fix and passes after, and the spec's mutant still fails. Then search the tree for the same form and convert each sibling or keep it with a reason | `.claude/rules/testing.md`, "Timing and processes" |
| The lease kit suspended a stalled owner inside its heartbeat's registry write, so the successor's takeover waited out the busy budget (run 48474251627, `0a84fc9`, `docs/plans/reports/m1-i1-task-16-win-busy.md`). U3bB-F1 had fixed the same race in `test_worker.py`'s helper only | Suspend a child only outside a database write (`suspend_outside_writes` in `tests/support/procs.py`). A race fixed in one test helper is searched for and fixed in every helper of the same form | `.claude/rules/testing.md`, "Lease kit"; `implementer.md` step 6 |
| Windows traps new in I1: `psutil` read a suspended tree as `[True, False]` stopped (run 48479552714, `901db0a`); deleting a vector file still mapped by the cache failed with WinError 32 (C1 run, `65e0666`); timer resolution (row 1). Sharpens M0's platform row | Three trap rows (below) | `.claude/rules/testing.md`, "Three systems" |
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

## Changes to apply

| Target file | Exact text | Lesson row |
|---|---|---|
| `.claude/rules/testing.md`, "Timing and processes", after the "Measure a bound" bullet (ADD) | "- An upper bound over an interval that holds a worker pass, a heartbeat or a database write is counted in passes, not seconds: assert that no whole pass starts after the deadline and ends before the event (spy on `_Runner._step`, or `worker_entry --pass-log` for a child). Hosted Windows runners showed 1.5 s writes and 3.4 s gaps. A lower bound in seconds allows one Windows timer tick." | 1 |
| `.claude/rules/testing.md`, "Measure a bound" bullet (SHARPEN): replace "Assume which of two contenders wins only when the protocol orders them" with | "Assume which of two contenders wins, or which of the outcomes the spec allows occurs, only when the protocol orders them; otherwise accept each allowed outcome and assert the rule. A count of log records reads only the logger the spec names." | 2 |
| `.claude/rules/testing.md`, "A failure seen only in CI" bullet (SHARPEN): replace "or with a delay injected at the suspected step." with | "or with a delay injected in `src/` at the suspected step, in a scratch worktree. The fixed test fails under the injection before the fix and passes after, and the spec's mutant still fails. Then search the tree for the same form and convert each sibling or keep it with a reason." | 3 |
| `.claude/rules/testing.md`, "Lease kit" bullet (ADD sentence) | "A child holding a lease is suspended only outside a database write (`suspend_outside_writes` in `tests/support/procs.py`); a child stopped inside its heartbeat write holds the registry's write lock." | 4 |
| `.claude/agents/implementer.md` step 6 (SHARPEN): after "list every other caller or path of the code you change" add | "(test helpers included: a race fixed in one kit is searched for in every kit of the same form)" | 4 |
| `.claude/rules/testing.md`, "Three systems" table (ADD three rows) | "\| `psutil` infers a Windows process's status from thread wait reasons, so `stopped` is unreliable \| Check `psutil` status on POSIX only; prove a suspend by its behaviour (no progress, a held lock stays held) on every system \|"; "\| A file still mapped into memory cannot be deleted on Windows (WinError 32) \| Close every map (the vector cache) before deleting its file \|"; "\| Windows timers tick at about 15.6 ms \| A lower bound in seconds allows one tick \|" | 5 |
| `.claude/rules/testing.md`, "Markers" bullet (SHARPEN): after "is marked `slow`." add | "A test that starts a child pytest, server or worker process is marked `slow` whatever its local time: hosted runners ran such tests at up to twice the local time. Treat an unmarked test over 1 s locally as over budget, and time a whole-tree scan after adding a pattern to it." | 6 |
| `.claude/agents/implementer.md` step 3 (SHARPEN): replace "`slow` for a call phase that may exceed 2 s." with | "`slow` for a call phase that may exceed 2 s on a hosted runner: any test that starts a child pytest, server or worker process, and any unmarked test over 1 s locally." | 6 |
| `.claude/agents/code-reviewer.md` "Test cost" (SHARPEN): replace "a test over 2 s without the `slow` marker" with | "a test over 2 s, over 1 s locally, or starting a child pytest, server or worker process without the `slow` marker" | 6 |
| `.claude/rules/testing.md`, "No process-wide state" bullet (SHARPEN): append | "Module-level state (a clock, a cache, a counter such as the `uuid7` last timestamp) changes only through `monkeypatch`, and the test that changes it asserts it is restored." | 7 |
| `.claude/agents/code-reviewer.md` "Test cost" (SHARPEN): in the process-wide state list, after "a fixed file name outside `tmp_path`," add | "module-level state changed without `monkeypatch`," | 7 |
| `.claude/rules/testing.md`, "A test that is merged, sped up or rewritten" bullet (SHARPEN): append | "Before merging or deleting a test, list each clause it asserts; each clause keeps a test and a planted fault, and the old test, taken from git, is run against that fault." | 8 |
| `.claude/agents/code-reviewer.md` "Test value" (SHARPEN): append | "For a merged or deleted test, run the old test from git against a fault the survivors should catch; a clause no surviving test catches is a `major` finding." | 8 |
| `.claude/agents/implementer.md` Report (SHARPEN): replace "a planted-fault record for each changed test;" with | "a planted-fault record for each changed test, each row giving the fault, the command and the result (\"not run\" is not a record);" and append to the paragraph: "Write the report last, then check every test name, count and \"none left\" in it against the tree." | 9 |
| `.claude/agents/code-reviewer.md` "Test value" (SHARPEN): replace "Check that the report holds a planted-fault record for every changed test." with | "Check that the report holds a planted-fault record, with command and result, for every changed test, and that the tests it names exist." | 9 |
| `.claude/agents/implementer.md` and `.claude/agents/code-reviewer.md`, the "Write paths relative to the repository" sentence (SHARPEN): append | "Quote a path form with placeholders (`<user>`, `<dir>`, `<uid>`) or describe it in words, and run `uv run pytest tests/docs/test_publishable.py -n 0` after your last file is written." | 10 |
| `.claude/rules/testing.md`, "Guard scans are heuristics" (SHARPEN): add "the timing scan (RDM-224), the publishable-tree scan (RDM-226)" to the list of scans, and append | "A scan walks paths relative to the repository root, lists its known limits in its docstring with a test for each, and plants each new form it learns." | 11 |
| `.claude/skills/start-milestone/SKILL.md` section 5 step 2 (SHARPEN): replace "then commit each task's files locally with its own message" with | "then commit each task's files locally, by path (`git commit -- <paths>`), with its own message: agents share one index" | 12 |
| `.claude/skills/start-milestone/SKILL.md` section 5 step 1 (ADD sentence) | "A task the coordinator or the owner does itself gets a report file like an agent's, with what it read back (settings, reviews done)." | 13 |

Already present, no change: P1's "two rounds, then stop" (`start-milestone` section 5 step 4,
held in U1); "Negative checks count ticks", the timing scan and the template database
(`testing.md`, CH-030); the planted-fault record (`testing.md`, `implementer.md`,
`code-reviewer.md`, CH-030, CH-031); the spec-edit suites and the hand start of `ci.yml`
(`testing.md`, `close-phase`, `start-milestone`, CH-034 to CH-036).

## Dropped

| Candidate | Reason |
|---|---|
| Documents-only CI skipped `config` and `pipeline` (U5-F1, PR-30) | Covered: `testing.md` "Shared working tree", RDM-225 (2) (CH-034, CH-037) |
| A close or check-in on a commit `ci.yml` did not run (U5-F3, U5-F7) | Covered: `close-phase` check 4, `start-milestone` step 6 (CH-035, CH-036) |
| Documents still giving the old run practice (U5-F4) | Fixed in place (CH-035); no recurrence |
| Plan review's 14 must-fix (PR-02, PR-04, PR-14, PR-16 tool behaviour; PR-06 to PR-10 publication) | The plan review caught them before code, as designed |
| History rewrite and publication | Went as planned; rewrite check 0 must-fix; evidence in `m1-i1-publication.md` |
| U2's pytest-hook findings (F1, F2, F5, F6, F10) | Specific to Task 7's harness, fixed once, no recurrence |
| `LeaseEnv` on `create_corpus`, `SLOT_POLL_S`, `ProcEnv.store` | Accepted cost items (U3b audit) |
| Pass-bounds agent stopped at a usage limit | M0's session-limit row covers it |
| A process stopped inside its heartbeat write blocks every registry write | Product limit, for the open-question sweep (spec 02), not a lesson |
| `tests/storage/test_multiprocess.py:68` (`max_ms <= 100`) | Watch item in the kickoff; never failed |
| Owner corrections | None recorded in I1 |
