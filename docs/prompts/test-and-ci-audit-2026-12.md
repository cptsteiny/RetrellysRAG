# Test suite, CI and public-repository audit (December 2026)

A record. It answers the owner's questions of 2026-12-06 about test-suite speed and
value, parallel testing, capability suites, hosted CI and making the repository public.
Nothing in it has been applied. Section 9 says how the specs, plans, skills and other
documents would change.

Inputs:

| Input | Where |
|---|---|
| Timed serial run at fc20d5c, Python 3.13, this Mac (18 cores) | Measured by the coordinator; figures below |
| CI history, 52 runs from 2026-11-20 to 2026-12-04 | `gh run list` and `gh run view` |
| Test value audit, storage concurrency files (269 tests) | `docs/plans/reports/test-audit-storage-concurrency.md` |
| Test value audit, storage data files (392 tests) | `docs/plans/reports/test-audit-storage-data.md` |
| Test value audit, everything outside `tests/storage` (593 tests) | `docs/plans/reports/test-audit-non-storage.md` |
| Public-readiness audit | `docs/plans/reports/public-readiness-audit.md` |

The three test audits read the code and did not run it, so their time estimates are
static guesses. Section 1's measurements override them where the two differ.

## 1. What the suite costs, measured

The figures come from one full serial run (`uv run pytest --durations=0 --junitxml`).

| Figure | Value |
|---|---|
| Tests collected and run | 1,809 items from 1,254 test functions; all passed |
| Wall time | 10 min 26 s |
| CPU used | 70 s (11 % of one core); the run spends 89 % of its time waiting |
| `tests/storage` | 600 s of the 625 s, across 894 items |
| Everything else | 25 s across 915 items |
| Tests of 1 s or more | 124 tests, 550 s (88 % of the time) |
| Tests of 5 s or more | 34 tests, 329 s |
| Tests of 10 s or more | 13 tests, 186 s |
| The other 1,685 tests | about 75 s together |
| Both Python versions, as every task currently runs them | about 21 min |

Time by file. The top ten are all storage files that start processes and wait for leases:

| File | Seconds |
|---|---|
| `test_lease_os_lock_retry.py` | 142 |
| `test_epoch_guard_m1.py` | 87 |
| `test_worker.py` | 85 |
| `test_lease.py` | 68 |
| `test_lease_released_at.py` | 36 |
| `test_vecfile.py` | 35 |
| `test_rebuild.py` | 33 |
| `test_lease_start_checks.py` | 23 |
| `test_worker_relocation.py` | 20 |
| `test_busy_cap.py` | 17 |

**The suite is slow because it waits, not because it computes.** Its slow tests start
worker and holder processes, then wait out real lease lapses (3 s), heartbeats (1 s),
worker idle exits (up to 10 s), and fixed `sleep` calls of 1.5 to 6 s that prove
something did *not* happen. The slowest single test takes 21 s (`test_three_process_race`).

The process multiplies this cost. Every task ran the full suite on both Python versions:
the implementer before hand-back, then the coordinator after the wave, plus the
reviewer's runs and a scratch-worktree run for every fix. P1 had about 30 tasks and fix
rounds, so this came to many hours of waiting. Section 9's process changes target it as
much as the test changes do.

## 2. Are the tests necessary and useful?

Mostly yes. The suite is not padded with vanity tests. Its cost sits in about 120
process-and-lease tests that are valuable but wait far longer than they need to.

| Class | Storage concurrency | Storage data | Outside storage | Total | Share |
|---|---|---|---|---|---|
| Keep: checks behaviour a spec states | 241 | 349 | ~518 | ~1,108 | 88 % |
| Merge: near-duplicate, fold or parametrize | 23 | 24 | ~44 | ~91 | 7 % |
| Weak: would pass with the requirement broken | 4 | 17 | ~29 | ~50 | 4 % |
| Vanity: ticks an ID, checks nothing | 1 | 2 | 0 | 3 | <1 % |

The weak tests that matter most:

| Test | Why it is weak | Matters because |
|---|---|---|
| `test_deleting_derived_files_loses_nothing__STO_001` (`test_maintenance.py:336`) | The test deletes `tmp` and `cache` itself and checks that the tables are unchanged. It never deletes vector or ANN files and never rebuilds them. Confirmed by the coordinator. | STO-001 has no other test, so STO-001 is effectively untested |
| Constant-against-constant and helper self-tests (`test_paths`, `test_schema`, `test_busy_cap.py:385`, `test_querylog_no_wait.py:459`, `test_reopen_after_crash.py:825`) | They test a helper or restate a constant | Trace check RDM-105 counts them as coverage |
| Spy-only STO-234 tests (`test_registry`, `test_corpus_store`); stand-in wiring tests (`test_notice`) | They assert a mock that the test set up itself | They pass whatever the product does |
| Change-detectors (`test_m0_order_of_work`, `test_milestones_are_m0_to_m7`) | They restate a document's current text | They break on edits and catch no fault |
| No-exception and mock-order tests (`test_entry_raises_the_open_file_limit`, `test_registry_factory_is_used`) | They pass even when the behaviour is wrong | They report false confidence |

The coordinator disagrees with one finding: `test_ip_notice_present__MST_140` checks
phrases in NOTICE, and MST-140 *is* a requirement on that text, so a phrase check fits
it. Each audit report lists every non-keep test with its line.

**Time saved by pruning: small.** Removing or merging every weak and vanity test would
save well under a minute. The reason to fix them is that each one falsely marks a
requirement as covered. Strengthening them, not deleting them, is the work.

## 3. Parallel testing

**Today the suite runs in one process.** `pytest-xdist` is not a dependency.

**Should it run in parallel? Yes. It is the largest single gain.** The run is 89 % idle
waiting, so parallel workers overlap the waits almost perfectly. Estimate: 625 s of test
time over 8 workers on this Mac gives about 80 to 120 s for the whole suite on one
Python version. The floor is the 21 s slowest test plus start-up. With section 4's
waiting cuts it falls further. I tried to measure this in a scratch worktree with a
temporary `pytest-xdist` overlay. The tool permission check blocked it, because it adds
a package outside the lock, so the figure is an estimate (section 8, step B1, measures
it).

**Is it safe?** The three audits checked every file:

| Risk | Where | Fix |
|---|---|---|
| Timing bounds that flake under load: lease lapse 3 s with heartbeat 1 s, `max_ms <= 100`, `took < 0.5` | Lease, worker, multiprocess and vecfile tests | A test time scale (section 4) and a `serial` group for the few true latency assertions |
| Pseudo-terminal and console tests | `cli/test_approval.py` | Run in the serial pass |
| `threading.active_count()` equality | `test_notice` | Compare against a baseline taken in the test |
| A file-system assertion that depends on the environment | `test_paths` | Make it relative to the probe's result |
| Tests that run a nested pytest or inspect the whole session | `test_harness_platforms`, completion and trace tests | Run in the serial pass; replace the nested run with a collection hook (section 4) |
| Shared paths, fixed ports, `chdir`, writes outside `tmp_path` | None found | — |

**A queue-and-worker design?** xdist already is one. With `--dist worksteal`, idle
workers take queued tests from busy ones, which suits a suite where a few tests run long.
A custom queue, remote runners or test sharding across machines would cost more than they
save at 1,800 tests. Sharding is worth revisiting only if CI's Windows legs stay above
10 minutes after these changes.

**The plan in short:** run `-n auto --dist worksteal` by default, and run tests marked
`serial` in a second short pass. A check fails any test that imports a timing constant
without the time scale, or any new process test that lacks `slow` or `serial`.

## 4. Other ways to gain time

In order of gain for the effort:

| # | Change | Estimated gain | Notes |
|---|---|---|---|
| 1 | **Run Python 3.12 less often.** The coordinator runs it at each review unit and check-in, not after every task; CI runs both on every code push | Halves local time per task | The 3.12 run caught real differences in M0 (`communicate()`), so it stays at unit boundaries |
| 2 | **Parallel workers** (section 3) | About 5× to 8× on the full run | One dev dependency, pytest-xdist (MIT) with execnet (MIT); SEC-302 review first |
| 3 | **A test time scale.** Lease lapse, heartbeat, idle exit and busy tick come from one test fixture with test values (for example lapse 1.5 s, heartbeat 0.3 s, idle exit 0.5 s [CAL]) | Roughly halves the 550 s of slow tests | Production defaults unchanged. The 3 s lapse was chosen for slow CI runners, so the scale is calibrated against Windows CI before it is lowered |
| 4 | **Condition waits instead of fixed sleeps,** about 25 places. A negative check ("does not happen") waits on a loop counter ("the worker ran 3 more ticks") instead of a fixed 1.5 to 6 s | 60 to 120 s serial | `rules/testing.md` already bans a bare sleep as an assertion; negative checks slipped through |
| 5 | **Merge the near-duplicate process tests,** about 15 in the lease and worker files | 40 to 80 s serial | Shared holder and child helpers are copied across four lease files; one helper kit |
| 6 | **Inner-loop suites** (section 5) | A task's edit-test loop drops from minutes to seconds | The full suite still runs once per task |
| 7 | **A migrated template database,** built once per worker and copied per test | 10 to 30 s serial (CPU) | Small here; it grows as M1 adds tables. Do it with #5 |
| 8 | **Cache repository-wide parses** (specs, plans, the test tree) at session scope; replace the nested pytest in `test_harness_platforms` with a collection hook | A few seconds | Cheap and tidy, low priority |
| 9 | **Mark slow tests honestly.** Today `slow` deselects nothing, and only 46 tests carry it | Enables #6 | A check flags an unmarked test over 2 s [CAL] |

Tried and rejected:

| Option | Why not |
|---|---|
| Test impact selection (`pytest-testmon` and similar) | It traces coverage, but the slow tests' work happens in child processes, so its picture of what a change affects would be incomplete. A plain map from capability suite to source package is enough. Revisit if the suite grows past about 5,000 tests |
| Skipping `F_FULLFSYNC` in tests | The CPU and wait profile does not point to it, and it guards real crash safety on macOS |
| A RAM disk for `tmp_path` | Same reason; fsync is not the bottleneck |

**Expected result, an estimate until B1 measures it.** The full local run falls from about
21 min (two versions, serial) to about 2 to 3 min (3.13, parallel, after #3 to #5). The
inner loop of one capability suite takes 5 to 30 s.

## 5. Capability suites

Yes. Use directories plus markers, and give one command per suite.

| Suite | Contents | Measured serial time |
|---|---|---|
| `docs` | `tests/docs`, `tests/tools`, milestone-scope, project, completion | about 3 s |
| `config` | `tests/config` | about 8 s |
| `storage-core` | `tests/storage` without `process` tests | about 60 s now; lower after #7 |
| `storage-process` | Tests marked `process` (lease, worker, holder, crash) | about 540 s now; about 60 to 90 s parallel after #3 to #5 |
| `interfaces` | `tests/api`, `tests/cli`, `tests/plugin`, harness | about 6 s |
| `pipeline` | `tests/ingest`, `tests/tiers`, `tests/model`, `tests/platform` | about 7 s |

How each run would use them:

| When | What runs |
|---|---|
| While writing a task | The task's suite or suites, plus `docs` |
| Before hand-back (implementer) | The full suite, parallel, on 3.13 |
| After a wave (coordinator) | The full suite, parallel, on 3.13, once for the whole wave rather than once per task |
| At a review unit and at a check-in | The full suite on 3.13 and on 3.12, plus the serial pass |
| CI on every code push | The full suite on Linux for both versions; Windows and macOS (section 6) |

A plan names each task's suites, so an implementer knows its inner loop.

## 6. CI

**Why it stopped.** Every job since 2026-12-04 15:15 reads "The job was not started
because recent account payments have failed or your spending limit needs to be increased".
It is billing, not a fault in the workflow.

| Measure (52 runs, 2026-11-20 to 2026-12-04) | Value |
|---|---|
| Billed minutes (Linux ×1, Windows ×2, macOS ×10) | about 5,640 |
| macOS share | about 4,000 (71 %) |
| Windows share | about 1,200 (21 %) |
| Linux share | about 435 (8 %) |
| Billed on pushes whose newest commit changed only documents | about 2,640 (47 %) |
| One full push at the end of P1 | about 270 billed minutes; Windows legs 15 to 18 min, others 8 to 9 min |

The private plan's allowance (2,000 to 3,000 Linux-equivalent minutes) covered about ten
full pushes a month. Standard GitHub-hosted runners are free for public repositories,
and their Linux and Windows runners have 4 vCPU and 16 GB, the D-049 baseline. The
self-hosted runner charge GitHub announced for March 2026 was postponed. Sources:
[GitHub billing for Actions](https://docs.github.com/en/billing/managing-billing-for-github-actions/about-billing-for-github-actions),
[GitHub 2026 pricing changes](https://resources.github.com/actions/2026-pricing-changes-for-github-actions/),
[GitHub changelog 2025-12-16](https://github.blog/changelog/2025-12-16-coming-soon-simpler-pricing-and-a-better-experience-for-github-actions/).

Changes worth making whether or not the repository goes public:

| # | Change | Effect |
|---|---|---|
| 1 | A docs-only push runs only a short Linux job (lint, `docs` suite, spec, doc and trace checks) through path filters | Removes about half the past spend |
| 2 | `concurrency: cancel-in-progress` for each branch | A superseded push stops paying |
| 3 | Push at check-ins, not after every commit | Fewer runs, each a meaningful state |
| 4 | Parallel workers in CI (`-n auto`); `setup-uv` cache on | Windows legs from about 17 min toward 4 to 6 min |
| 5 | Timeouts for each job (`timeout-minutes`) | A hang cannot burn hours |
| 6 | A manual and nightly trigger for the full matrix | The full run is available without a push |

**The options for CI** (the earlier question, now with the evidence):

| Option | Cost | Fit |
|---|---|---|
| **(b) Make the repository public now, with changes 1 to 6.** Recommended | Free for standard runners; the full matrix on every code push | Gives three systems on every change and the D-049 baseline runners; needs section 7 first |
| (a) Stay private: Linux on every code push, the full matrix by hand once per phase | About 60 to 100 billed minutes a month after the changes; within the allowance | Windows and macOS faults surface only at phase end. In P1 several surfaced mid-phase (the Windows lock and disk I/O traps) |
| (c) Paid minutes or a self-hosted runner on the owner's machine | Paid: about $0.06 to $0.08 per macOS minute. Self-hosted: the owner's machine and its upkeep | Self-hosted macOS covers only macOS; Windows would still cost |

## 7. Making the repository public: what it takes

**Verdict: about half a day of work plus three owner decisions.** No secrets were found
anywhere in history. The workflow is already safe for a public repository: actions are
pinned by SHA, the token is read-only, there is no `pull_request_target`, and it uses no
secrets.

Must do first:

| # | Item | Effort | Owner decision? |
|---|---|---|---|
| P1 | **Copyrighted full text in history:** `docs/research/benchmarks/fed.txt` is the full text of Shokouhi and Si, *Federated Search* (2011), 231 KB, added in c00f8f5. Deleting the file does not remove it from history. Confirmed by the coordinator | See P2 | Yes |
| P2 | **Personal data in commit metadata:** all 305 commits carry the owner's personal name and Gmail address. The GitHub account name is public anyway | Rewrite: 2 to 3 h with checks | Yes |
| P3 | **Docling code copies:** `docs/research/benchmarks/docdoc.py` (253 KB) and `b_base.py` are copies of Docling code (MIT). Delete them, or credit them in NOTICE | 15 min | Recommended: delete |
| P4 | **A local user path** at `docs/plans/reviews/m1-p1-r11-originals-purge.md:29`; scratch files in `docs/research/benchmarks/` | 15 min | No |
| P5 | **Community files:** SECURITY.md (private vulnerability reporting), CONTRIBUTING.md (it states that the project is spec-driven and not yet taking code), CODE_OF_CONDUCT.md; an install and status section in the README | 1 to 2 h | No |
| P6 | **D-047 says "private until the first release (M1)"**, and the M1 phase map puts going public in P7, asking the owner first | A new decision | Yes |
| P7 | **Settings once public:** secret scanning and push protection, Dependabot alerts, a ruleset on `main` (no force-push or deletion), approval before workflows run for outside contributors | 30 min, owner's account | Yes; owner-only |
| P8 | `CLAUDE.md` lists `docs/reference/`, which does not exist | 5 min | No |

**Handling history (P1 and P2).** Options:

| Option | What it means | Trade-off |
|---|---|---|
| **(i) Rewrite into a new public repository.** Recommended | In a fresh clone, `git filter-repo` drops `fed.txt` and the Docling copies from every commit and maps the author to the GitHub noreply address (the name too, if the owner wants). A script maps the 96 commit hashes cited in the docs to their new values, using filter-repo's commit map. Push to a new public repository; the current private one stays untouched as the archive | Keeps the full, citable history. No force-push to the existing repository. About 2 to 3 h with verification |
| (ii) A new public repository from one squashed commit | History starts at publication; the private repository is the archive of everything earlier | Quickest (1 h). Every commit hash in the docs then points into a private archive that readers cannot see |
| (iii) Make the current repository public and rewrite it in place | Same as (i), but force-pushed over the existing history | Destroys the original; the CLAUDE.md rule against force-pushing would need an exception. Not recommended |

Whichever option, future commits use the noreply address (`git config user.email`, a
local setting for this repository only).

**Should it go public before M1 ends?** It is the owner's call. D-047's reason for "after
the first release" was to show a working product first. Against that: CI now costs money
or coverage, the PyPI name is already reserved, and an unfinished repository with a clear
README status line is normal practice. I recommend going public now, with the README
saying plainly that the project is pre-release and not yet usable.

## 8. Recommendation: an interim phase, "M1 I1 Test and CI foundation"

Insert one short interim phase between P1's close and P2's planning. P2 to P7 would build
on a suite that runs in minutes and a CI that runs on every push. Each later phase then
gains more than this phase costs. P1 adds about 900 tests and P2 to P6 will add several
times as many, so the cost grows if nothing changes.

**Order:**

1. **P1 close, now, in a new session** (`close-phase`). It records "complete locally" and
   carries check 7 (the hosted CI run) as an open item. Its lessons include this audit's
   findings. Its next kickoff is for I1, not P2.
2. **I1 planning** (Opus, high). A short plan in the usual form: requirements, tasks,
   waves, review units and check-ins. Owner decisions first (D-111 to D-113, below).
3. **I1 implementation** (Opus, medium), four segments:

| Segment | Work | Ends at |
|---|---|---|
| A. Decisions and publication | D-111 to D-113 recorded; P3, P4, P5, P8 done; history rewritten (option i) and the new public repository created, both with the owner present; P7 settings by the owner | C1 |
| B. Speed | B1: add pytest-xdist (SEC-302 review, register entry) and measure serial against parallel. Then the time-scale fixture, condition waits, merging duplicate process tests, the shared lease helper kit, the template database, the `process` and `serial` markers, and the suite commands | C2 |
| C. Value | Strengthen STO-001 and the other weak tests whose requirement has no other good test; fold the merge candidates; delete helper self-tests and change-detectors; each change shown red against a planted fault (mutation-style), per `rules/testing.md` | C3 |
| D. CI | New workflow (section 6 changes 1 to 6); first full green matrix on the public repository. That run also closes P1's check 7 | C4, then I1's close |

Size: about 12 to 16 tasks, two implementation sessions. Segments B and C touch the same
test files, so their tasks pair up by file, one review unit per file group. Review focus:
an existing test must keep failing when its requirement is broken (the test-first rule
applies to test refactors too).

**If the owner prefers to stay private,** I1 still runs. Segment A shrinks to the clean-up
and community files (ready for later), and D-112's CI split follows option (a).

## 9. How the documents and tools would change

All changes in place, each with a `CH-NNN` row, per the in-place rule.

### Decisions (`change-decision`)

| Entry | Content |
|---|---|
| D-111 | **Public now.** Supersedes D-047 part (3): the main repository becomes public at I1, before the first release, with a pre-release README. Also records the history option (i) and the noreply author address |
| D-112 | **Test and CI policy.** The tiers of section 5 (which suite runs at which step); 3.12 at review units, check-ins and in CI; the CI triggers of section 6; parallel by default with a `serial` pass; push at check-ins. Supersedes nothing; refines the M0 working agreement that every task runs both versions |
| D-113 | **pytest-xdist** as a dev dependency (MIT, with execnet, MIT), after its SEC-302 release-history review |

### Specs

| File | Change |
|---|---|
| Spec 16 (roadmap) | New requirements, placed in M1 phase I1. RDM-222: the suites are defined, and each test belongs to exactly one. RDM-223: the suite passes in parallel, and only tests marked `serial` run alone. RDM-224: time budget, the full parallel 3.13 run within N min [CAL] on the baseline and no unmarked test over 2 s [CAL]. RDM-225: CI triggers and path rules. RDM-226: no test is the only test of its requirement while it would pass with that requirement broken; checked by review, with a mutation sample at each phase close. Section 11's map gains these rows; the M1 "Delivers" line gains them; P7's text loses "the public repository" |
| Spec 15 (security) | The dependency register gains pytest-xdist and execnet (SEC-302) |
| Spec 16 risks table | The row about untested file-lock behaviour says it is tested on all three systems on every code push |

### Plans and kickoffs

| File | Change |
|---|---|
| M1 phase map | A row for I1 between P1 and P2, with its requirements (RDM-222 to RDM-226), entry (P1 closed locally) and exit (C4 green); P7 drops the public-repository step |
| New plan `docs/plans/<date>-m1-i1-test-ci-foundation.md` | As in section 8 |
| M1 kickoff | Next step I1, not P2; "Resume here" updated; the CI-pending row becomes "closed by I1 segment D" |
| P1 plan | Unchanged (frozen); its close line points to I1 for check 7 |

### Governance, skills, agents, helpers

| File | Change |
|---|---|
| `CLAUDE.md` | Commands table: one line per suite, the parallel full run, the serial pass, 3.12. Rule 9: CI on every code push once public; push at check-ins; noreply address. "Where things are": `docs/reference/` removed. Rule 3 gains: "a test that would pass with its requirement broken does not count" |
| `.claude/rules/testing.md` | New "Speed and parallel safety" section: the time-scale fixture, condition waits for negative checks, `process` and `serial` markers, no unmarked test over 2 s [CAL], no global state (the xdist rules from section 3), the shared lease helper kit, the template database. Its "Three systems" table says CI runs them on every push |
| `.claude/rules/python.md` | Nothing, unless the time scale needs a production hook (it should not; tests pass timings through configuration) |
| `implementer` agent and `agent-implementer.md` brief | Inner loop: the task's suites. Before hand-back: the full parallel suite on 3.13, not 3.12 (the coordinator runs that at the unit). Any new process test carries `process`; any test over 2 s carries `slow` |
| `code-reviewer` agent and brief | Two new review checks: test value (would the test fail if the requirement broke? name the planted fault) and test cost (new fixed sleeps, unmarked slow tests, parallel-unsafe state) |
| `start-milestone`, section 3 | A plan names each task's suites and estimates any new slow tests |
| `start-milestone`, section 5 | After a wave: one parallel full run for the wave. At a review unit and at a check-in: 3.13 and 3.12 plus the serial pass. Push at check-ins |
| `close-phase` | A completion check: the hosted CI matrix green on the closing commit, compared with the time budget (RDM-224), with the slowest-tests report filed. Lessons include the suite-time trend. Mutation sample of new tests (RDM-226) |
| `plan-reviewer` | Must-fix row: a task with process or lease tests that names no time-scale or suite plan |
| `WORKFLOW.md` | Commands for the suites; when CI runs; push at check-ins; the I1 phase in the chart |
| `tools/` | `tools/test_budget.py`: reads a pytest JUnit or durations file, fails an unmarked test over the budget, and prints per-suite totals for the close. A conftest check that fails the session on a skip under the RDM-102 paths, replacing the nested pytest |
| `pyproject.toml` | pytest-xdist in `dev`; `addopts` gains `-n auto --dist worksteal`; markers `process` and `serial` |
| `.github/workflows/ci.yml` | Section 6 changes 1 to 6 |
| Memory "no CI until go-ahead" | Removed once CI runs again; the rule lives in CLAUDE.md rule 9 |

## 10. What needs the owner

1. **Go public now (D-111)?** Recommended: yes, before P2.
2. **History:** option (i), a rewrite into a new public repository (recommended); (ii), a
   squashed fresh start; or (iii), rewriting this repository in place. Also: keep your
   name on commits with a noreply email, or use the account name only.
3. **`fed.txt` and the Docling copies:** delete (recommended), keeping a reference to the
   source in the benchmark notes.
4. **The interim phase I1** between P1's close and P2 (recommended), and the order of
   section 8.
5. **Permission for step B1:** adding pytest-xdist through uv, after its licence and
   release-history check.
