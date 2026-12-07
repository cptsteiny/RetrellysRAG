# M1 P1 lessons: draft for `close-phase` step 2

A collation for the coordinator, not the lessons file itself. Sources: review files
`docs/plans/reviews/m1-p1-*.md` (R1 to R12 with their re-reviews and audits, the two plan
reviews, the spec clarification review); agent reports `docs/plans/reports/m1-p1-*.md`; the
test and CI audit `docs/prompts/test-and-ci-audit-2026-12.md` with its three test-audit
reports and `public-readiness-audit.md`; the I1 plan
`docs/plans/2026-12-06-m1-i1-test-ci-foundation.md`; `docs/changes.md` CH-001 to CH-013;
`git log` from c676ded to 4d5fa39.

Status words: **ALREADY** means the rule is in force (or placed in an approved I1 task) and
the line is quoted; **NEW** gives the exact text to add at the target. "Sharpens M0 row"
names the row of `docs/plans/m0-lessons.md` section 1 that the lesson extends.

## 1. What went wrong, and the rule that now prevents it

| Pattern (evidence) | Rule now in force | Where |
|---|---|---|
| L1. Fixes of review findings broke something else; re-reviews of fix batches found six new must-fix findings: FB1-F1 (the R1-F2 fix made a concurrent writer read-only for life), RF10-F1 (FB-10's busy hold made `_step` loop without end), RF10b-F1 and RF10c-F1 (each new hold length moved the starvation case), FB13b-F2 (STO_DB_READONLY change altered a read-path code), FB13b-F3 (a widened bound lost its teeth). R7 took four rounds and ended in an owner decision (D-110, STO-347). Sharpens M0 row "Check-then-act concurrency defects ... two or three fix rounds" | ALREADY (re-review): "Dispatch the `implementer` with the finding; review its fix again (a short review is enough for a small fix)". NEW (skill, after the outcome table): "**Two rounds, then stop.** When the re-review of a second fix round on one mechanism finds a new must-fix, dispatch no third patch. Write down the invariant the mechanism must keep and every case it must hold, including each case an earlier round broke; fix against that list, or bring the trade-off to the owner." NEW (implementer, How to work): "For a review fix, list every other caller or path of the code you change and the test that covers each, and say whether the fix moves the failure to another case." | `start-milestone` section 5 step 4; `implementer.md` How to work |
| L2. Errors still took the wrong class at boundaries, most often from a rule of the form "everything else is X": R1-F1 and R2-F1 (probe swallowed BUSY), R4-F1 then FB4-F1 (a damaged FTS5 index reported as a malformed expression), R11-F2 (raw `OperationalError` escaped; the test injected a `STO_DB_BUSY` the code cannot raise), R5-F1, R5-F2, R7-N1, RF10-N1, FB3-F1, FB13b-F2. FB-7's allow-list of FTS5 parser messages closed R4 (about 60,000 generated expressions, all classified). Sharpens M0 row "Errors mapped to the wrong class at a boundary" | ALREADY: "Where the task adds a boundary that catches errors ... write down which error means retry, pause, fail or halt, and test each class" (`implementer.md` step 5). NEW: "An error classifier maps by an allow-list of what it knows: a library error code, plus a message prefix where the code is shared. Anything else keeps its own class or propagates. Test each class with an error the real library raises (a real busy, read-only or damaged database), not an exception built by hand, and test that an unknown error is not swallowed." | `.claude/rules/python.md` |
| L3. Guards and branches survived their own removal: R11-F1 (five purge guards, 130 tests pass on each mutant), R12-F1 (a mutant passes all 12 STO-347 tests), R4-F2, R4-F3, R4-F6, FB1-F3, FB7-R3-3, FB9-F1, R9-F3, R9-F8, R6-F5 (test asserted its own call). FB-7's red run failed only with `TypeError: unexpected keyword argument`, which proved the API was new, not that the behaviour was missing. Sharpens M0 row "Tests that passed with the requirement broken" | ALREADY: "Show the red run before the code" and "A test of existing code must fail on the code before the change" (`testing.md`). NEW (`testing.md`, "Test first, and prove it"): "Every guard or branch the code adds for a named race or failure has a test that fails when that guard alone is removed. A red run that fails only with `TypeError` or `AttributeError` on a new signature shows that the API is new, not that the behaviour was missing; show the behaviour red too." NEW (implementer, Report): "a table of each guard the task adds, the test that covers it, and the mutant that test fails on." I1 Task 15 later extends the planted-fault record to changed tests | `.claude/rules/testing.md`; `implementer.md` Report |
| L4. The test audit found about 50 weak tests and 3 vanity tests counted as coverage; STO-001's only test never deletes or rebuilds a vector file; spy-only STO-234 tests, constant-against-constant tests and change-detectors | ALREADY placed: I1 Task 10 ("STO-001 ... a test that deletes every derived file a corpus has ... Planted fault: a rebuild that skips one derived kind"), Tasks 11 and 13 (every non-KEEP item), Task 15 (CLAUDE.md rule 3 gains "a test that would pass with its requirement broken does not count"; `code-reviewer` gains "test value (name the planted fault each new or changed test fails on)") | I1 Tasks 10, 11, 13, 15 |
| L5. Timing bounds failed on slow runners, and a fix widened one until it passed a mutant twice the spec's interval (FB13b-F3). Other causes: measuring from a step the platform controls (STO-163: Windows releases a dead process's lock late), assuming which of two unordered contenders wins (fb-11-ci: the probe or B's heartbeat takes `worker.lock`), borrowing a token from the registry row before step 6 raised the fence (R10 flake verdict), sending `go` before the branch under test (R8-F1). Sharpens M0 row "Windows and CI exposed what local macOS runs hid" | ALREADY: "Tests that race processes or threads use generous margins and condition waits (`wait_for`), never a bare `sleep` as the assertion" (`testing.md`). NEW (`testing.md`, "Timing and processes"): "Measure a bound from the event the spec names (the slot is free, the fence is raised), not from a step whose length the platform controls (process exit, a lock release on Windows). A bound widened to cure a flake must still fail on a mutant that breaks the spec's bound, for example twice the stated interval; record that mutant. Assume which of two contenders wins only when the protocol orders them, and never read a token or other protocol state before the step that makes it valid." | `.claude/rules/testing.md` |
| L6. Failures seen only in CI: the macOS STO-343 failure was not reproduced locally and stayed open across four runs; the STO-163, STO-193 and R10 flakes were settled only once reproduced (36 CPU-bound processes beside the test; a 0.6 s delay injected at `_become_holder`; a 4.5 s stall of the holder) | NEW (`testing.md`, "Timing and processes"): "A failure seen only in CI is reproduced before it is called fixed: under load (CPU-bound processes beside the test) or with a delay injected at the suspected step. If it cannot be reproduced, the test gains diagnostics (the holder's stacks, the events it saw) and the kickoff keeps the item open until CI passes." | `.claude/rules/testing.md` |
| L7. CI found a product defect local runs hid: on Windows 3.13 a busy pass counted as idle time, so the worker exited "idle" with due work (FB-10 CI section). CI then stopped on billing on 2026-12-04; macOS took 71 % of billed minutes and doc-only pushes 47 %; Windows branches (reaper on thread end, `BEGIN IMMEDIATE` probing, the FB-5 `mode=ro` probe) have run nowhere since. Sharpens M0 row "Windows and CI exposed what local macOS runs hid" | ALREADY placed: D-112; I1 Task 14 (path filters, `cancel-in-progress`, `timeout-minutes`, cache); I1 Task 16 and the kickoff's deferred row "P1 check 7 ... The run also proves the STO-163 and STO-193 flake fixes on Windows and re-checks R10's give-up path (708b753)" | I1 Tasks 14, 16 |
| L8. The suite grew from 1,116 tests (about 3 min) to 1,809 items (10 min 26 s serial on 3.13, about 21 min on both versions) and every task ran it twice; 89 % of the time is waiting; fixed sleeps of 1.5 to 6 s prove negatives in about 25 places although `testing.md` bans a bare sleep as an assertion; `slow` deselects nothing | ALREADY placed: D-112, D-113; I1 Tasks 6 to 9 and 12 (xdist, suites, "Negative checks count ticks, not seconds", the timing scan); Task 15 (implementer: "inner loop on the task's suites; before hand-back the full parallel run and `--serial` on 3.13, not 3.12") | I1 Tasks 6 to 9, 12, 15 |
| L9. Contract suites left out obligations the protocol states: R4-F5 (notice, refusal, `ValueError`), R6-F1 (rejection of non-finite vectors not on the protocol), R1-F3 (byte rule of `StoredVector.vector`), R8-F8 (the suite never reaches the file path), FB3-F2 (an empty return that still changed rows) | NEW: "A protocol's contract suite covers every obligation the protocol states: each refusal, error, notice and type or byte rule, for every backend and storage type. An obligation written only in a docstring is untested until the suite checks it." | `.claude/rules/python.md` |
| L10. `INSERT OR REPLACE` and `UPDATE OR REPLACE` bypass guard triggers: R1-F4 (told to Tasks 13 and 15 at dispatch), then FB13a-N2 (`UPDATE OR REPLACE` still deleted a kept origin record) | NEW: "On a table with guard triggers or fixed columns, never use `INSERT OR REPLACE`, `UPDATE OR REPLACE` or an upsert: REPLACE deletes the old row without firing its UPDATE triggers. Guard triggers refuse the REPLACE path too, with a test for each." | `.claude/rules/python.md` |
| L11. Stored derived values went stale when their input changed: R9-F1 (an index header changed in place kept its keyword row and vector; a spec gap that reached P2 planning), R9-F2 (context prefixes), R9-F3 (the DAT-170 audit read the flag it should check), R1-F5 (`input_fingerprint` frozen), R6-F3 (a refused re-embed left the old row serving), R3-F5, FB13a-N1 | NEW row in "What to check": "\| Derived data \| A stored value derived from another (an index row, a vector, a fingerprint, a flag) has no named task that refreshes or invalidates it on every change of its input, changes in place included; or an audit of it reads the stored value instead of recomputing it from the source \|" | `.claude/agents/plan-reviewer.md` |
| L12. About ten findings were handed to later tasks "at dispatch" (R1-F4, R1-F8, R1-F9, R4-F8, R5-F6, R5-F8, FB4-F2, FB9-N1, FB9-N3, R11-N4). Task 21's report answered its seven items in a table, which R10 could check; R1-F4's note was met only in part (FB13a-N2) | NEW (implementer, Report, after "the task identifier"): "each item the dispatch hands over from earlier reviews, with how it was met and the test that shows it;" | `implementer.md` Report |
| L13. A fix batch in flight blocked a wave task: Task 21 could not edit `worker.py` while FB-10 held it, so it shipped a patch file and left four tests red in the tree (without the patch a holder claimed and requeued 243 times in 3 s). Whole-suite runs failed on other agents' uncommitted work (FB-13b on FB-13a's area; Task 23 on Task 24's half-written file). Sharpens M0 row "Parallel agents in one tree made whole-suite results unreliable" | ALREADY: "tasks in a wave touch disjoint files" (`start-milestone` section 3). NEW (section 5 step 1): "A fix batch in flight owns its files like a wave task. A task that needs one of them waits for the batch's commit, or takes the batch's work into its own dispatch." | `start-milestone` section 5 step 1 |
| L14. A reviewer's probe directory `tests/_review_r7fb10c/` was collected by Task 21's whole-suite run (two failures not its own). Under I1 Task 7 "a new directory fails collection until the table names it", every reviewer probe directory would fail collection for every agent | NEW carry-forward for I1 Task 7: "The suite table ignores `tests/_review_*` (`collect_ignore_glob` in `tests/conftest.py`), so a reviewer's probes neither fail collection nor enter other agents' runs; the reviewer runs its probes with that path named. Test: a planted `tests/_review_x/test_p.py` is not collected by a plain run." Check that pytest honours a named path inside an ignored glob before choosing the mechanism | I1 plan, Task 7 (and `code-reviewer.md` Evidence rule if the run command changes) |
| L15. A local user path reached a committed review file (R11 review line 29; corrected under CH-012). CLAUDE.md rule 10 was broken and nothing checked it | ALREADY placed: I1 Task 2 `test_publishable_scan_finds_planted_files__RDM_226` (a planted home-directory path of each platform form is reported). NEW (code-reviewer, Evidence rule; implementer, Constraints): "Write paths relative to the repository; never paste the absolute path of a scratch worktree or a home directory (CLAUDE.md rule 10)." | I1 Task 2; `code-reviewer.md`; `implementer.md` |

NEW rows and their targets: L1 (`start-milestone` s5, `implementer.md`), L2 (`python.md`), L3
(`testing.md`, `implementer.md`), L5 and L6 (`testing.md`), L9 and L10 (`python.md`), L11
(`plan-reviewer.md`), L12 (`implementer.md`), L13 (`start-milestone` s5), L14 (I1 Task 7),
L15 (agent files). ALREADY placed: L4, L7, L8 (I1), and L15's guard (I1 Task 2).

Notes for applying them:

- `testing.md` is titled "Tests: what M0 taught"; with L3, L5 and L6 its title could become
  "Tests: what the milestones taught". I1 Task 15 also edits it (a "Speed and parallel
  safety" section), so apply these first and tell I1 Task 15's dispatch.
- L14 changes an approved I1 task. It is a low-risk deviation inside the plan's spirit; add it
  to Task 7's step 1 and step 2 in place with a CH row.

## 2. Considered and dropped (no target, or already in force)

- Raw SQL from `ingest` against storage tables (R9-F7): one instance; `python.md` already
  says "A subpackage imports another only through that subpackage's public interface".
- Lease liveness across corpora (FB6-N1), the wall-clock busy hold (RF10-N2), relocation
  repair under a later generation (RF14-N1): product items already placed in P5 or P6 or
  accepted by the spec; no rule would change.
- The end-of-phase spec clarification: about 29 spec points from the reviews were batched
  into one pass (a664130, d0fedd7) and reviewed. It worked; the M0 rule (implementers state
  each deviation with the spec text it reads) is enough.
- The plan review found the design races early (PR-4, PR-5, PR2-1: 9 plus 1 must-fix). It
  worked as designed; no change.
- Owner corrections during the phase (coordinator picks model and effort, db97136; planning
  and implementation in separate sessions, 1f65d9b; check-ins, in-place editing, the
  `close-phase` skill): already applied (CLAUDE.md rule 2 and "Sub-agents", CH-001, CH-002,
  CH-011).
- Session limits and stalled agents: no new evidence in P1's reports; the kickoff's
  "Session limits and stalls" covers them.

## 3. Process facts worth knowing

- P1 ran from 2026-11-29 (plan) to 2026-12-05 (complete locally): 107 commits, 22 of them
  kickoff-state commits; 91 requirements; Tasks 1 to 24 plus the STO-347 addendum.
- Review: 12 units (R1 to R12). Fix work: 14 fix batches (FB-1 to FB-14; FB-8 folded into
  FB-13b, FB-13 split into a and b), FB-10's three follow-ups, and three separate fix
  dispatches (macOS CI fix, `STO_DB_READONLY`, the R12 round).

  | Unit | Fix rounds to close | Unit | Fix rounds to close |
  |---|---|---|---|
  | R1 and R2 | 2 (FB-1, FB-5; R1-F6 in FB-13b) | R7 | 4 (FB-10 and three follow-ups), then D-110 and R12 (1) |
  | R3 | 4 (FB-2, FB-7, FB-13b, direct) | R8 | 3 (FB-11, macOS CI fix, FB-13b) |
  | R4 | 2 (FB-4, FB-7) | R9 | 3 (FB-12, FB-13a, direct) |
  | R5 | 1 (FB-6) | R10 | 1 (FB-14, plus a test-only flake fix) |
  | R6 | 1 (FB-3) | R11 | 2 (FB-9, FB-13b) |

- Re-reviews of fixes found 6 new must-fix findings (L1). Concurrency and error-class units
  (R3, R7, R8, R9) took three or four rounds; contained units (R5, R6, R10) took one.
- Suite at P1's end (ce3b94f, 3.13, 18-core Mac, serial): 1,809 items from about 1,250 test
  functions; 10 min 26 s; CPU 70 s; `tests/storage` 600 of 625 s; 124 tests of 1 s or more
  take 88 % of the time; slowest test 21 s (`test_three_process_race`). Both versions: about
  21 min. At M0's end: 1,116 tests, about 3 min.
- Test value (three audits): keep 88 %, merge 7 %, weak 4 %, vanity under 1 %.
- CI, 52 runs from 2026-11-20 to 2026-12-04: about 5,640 billed minutes (macOS 71 %, Windows
  21 %, Linux 8 %); 47 % on pushes that changed only documents; one full push at P1's end
  about 270 billed minutes; Windows legs 15 to 18 min. Stopped by billing on 2026-12-04, so
  P1 closes "complete locally" with check 7 carried to I1 Task 16.
- CI-only failures in P1: one product defect (busy pass counted as idle, Windows 3.13) and
  five test races (R8-F1 Windows; STO-343 macOS, four runs; STO-163 and STO-193 Windows 3.12;
  M0's STO-191 on slow macOS, 64bf44f).
- Plan review: 9 must-fix, then 1 must-fix on the re-review, before approval.
- Deferred findings carried in the kickoff at P1's end: 24 open rows, each with a target.
