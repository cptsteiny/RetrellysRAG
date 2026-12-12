# Spec review: the CH-056 edits (bounded `embed` jobs and one write step)

Scope: the CH-056 edits only. They fix `docs/specs/reviews/p2-planning-reembed-marks.md` (M-1 to
M-5, S-1 to S-11). Sources: the CH-056 row in `docs/changes.md` and the writer's report
`docs/plans/reports/m1-p2-task-01-review-fixes-e.md`. CH-054 to CH-056 are now committed together
(70ce576), so I isolated CH-056 by comparing the current text with the text the marks review
quoted. Text read:

- spec 02: section 5 `reembed_marks`, STO-093, STO-103, STO-105, STO-107, STO-109, STO-124,
  STO-160, STO-164, section 18 `JobQueue`;
- spec 04: 5.3, TIR-007, TIR-025, TIR-026, TIR-028, TIR-061, TIR-063, TIR-125, the origin table;
- spec 03: ING-012, ING-031, ING-251, ING-253;
- spec 13: section 4 and step 7, OPS-017, OPS-020, OPS-030, OPS-032, OPS-080 to OPS-089 and the
  outcome table, OPS-101, OPS-134, OPS-164;
- spec 15: SEC-093;
- spec 16: rows and 11.2;
- the phase map: sections 2, 3, 5, 5.1 and 5.2;
- D-010, D-058 and D-092.

The P2 plan is out of scope.

## Checks run

| Command | Exit | Result |
|---|---|---|
| `uv run python tools/spec_check.py` | 0 | 1893 defined, no duplicates, 0 undefined; 396 ranges, 0 problems |
| `uv run python tools/doc_check.py decisions` | 0 | No output |
| `uv run python tools/doc_check.py open-items` | 0 | Listing only |
| `uv run pytest -q --suite docs --suite config --suite pipeline` | 1 | 947 passed, 1 failed: `test_m0_order_of_work__RDM_210` ("the plan is not approved ('Status: Draft, in plan review')"). This failure is expected while the P2 plan is a draft. There are no other failures |

## Must fix

### MF-1. No storage write changes the consent fields of a job that already exists. Step 7 now covers only a new job (spec 13 step 7, OPS-017, OPS-084, OPS-089; STO-160, STO-164, spec 02 section 18)

CH-056 rewrote spec 13 step 7 as a general rule: "`request_consent` writes no job: the caller
writes it `paused` with `needs_consent`, its `wait_for` and the `approval_id` (STO-160)". STO-160
now sets these fields only at enqueue. No storage primitive changes `consent_ref`, `wait_for` or
`approval_id` on a job row that already exists. `JobQueue` in section 18 lists none. The M0
`resume` (STO-164) clears only `pause_reason` and `control`. The code has no such write either:
`storage/jobs.py` has `set_control` and `resume` only. The removed `release_in` was the only path
the spec gave.

CH-055 placed `cpu-heavy` consent in M1, so M1 needs three such writes:

- **Approval (OPS-089, P3).** It must clear `wait_for` and `approval_id`, set `consent_ref` and
  set the job `queued`. It must also check that the job still waits on this `approval_id`, so a
  stale approval cannot release a job that has asked again. TIR-063's M1 test relies on it ("whose
  approval with `retrellys approve` makes it `queued`").
- **Expiry (OPS-089 table, OPS-084).** "the job stays `paused`, `approval_id` cleared, `wait_for`
  kept".
- **Asking again (OPS-017).** `resume` on a `consent` job runs the procedure again. At step 7 the
  caller is `resume`, and the job already exists, so step 7's "the caller writes it" cannot
  apply.

In M4 the same gap affects the `overrun` pause (OPS-033) and the new `consent` request after a
`cloud_permission` approval (OPS-089 table). The P3 implementer would have to design this
primitive and its compare-and-set conditions.

Fix:

1. Add an any-process primitive to STO-160 or STO-164, and to the `JobQueue` row (M1). Proposed
   wording: "`set_consent_wait(job_id, wait_for, approval_id)` and `settle_consent(job_id,
   approval_id, outcome, consent_ref)`. Each is one compare-and-set on `state = 'paused' AND
   pause_reason = 'consent' AND approval_id IS ?`. `settle_consent` with `approved` clears
   `wait_for` and `approval_id`, sets `consent_ref` and sets `queued`. With `expired` it clears
   `approval_id` and keeps `wait_for`. A miss changes nothing and returns false, and OPS-089 then
   ends the request `failed` with `job_gone`."
2. In step 7, write: "for a job not yet written, the caller writes it ... (STO-160); for a job that
   exists (OPS-017, OPS-033, OPS-089's follow-on request) the caller sets its wait through
   `set_consent_wait`".
3. Add test clauses:
   - an approval with a stale `approval_id` leaves the job `paused`;
   - expiry clears only `approval_id`;
   - `resume` after expiry stores the new `approval_id`.
4. Add the primitive to the STO-160 row of spec 16 and phase map section 5 (P3, or P2 if P2
   builds STO-160).

### MF-2. The bound is not exact: some work inside the bound comes after the estimate, so a `free` job can run for hours without D-092's question (spec 04 5.3 "Bounded jobs", TIR-061; D-092, D-010, OPS-032)

TIR-061 says: "The job embeds nothing outside its bound, so its class, estimate and any consent
cover what it does." 5.3 "Bounded jobs" then admits an exception: "a chunk at or below the bound
that comes to want a vector later, when it is indexed again; such a chunk usually gets a copy of
its orphaned vector by hash (TIR-060)". Wanting chunks are selected by `chunk_seq` at or below the
bound, not by when they came to want a vector. A chunk becomes indexed again under its old
`chunk_seq` whenever a `searchable` version places a kept `chunk_id` again (DAT-012). Two examples:

- an edit that is reverted;
- a document removed and declared again under the same root identity (ING-019).

The copy by hash happens only within `data.vectors.reuse_grace_hours` (24 `[CAL]`, and 0 turns
reuse off, STO-103) and only for unchanged index text. Here is one path, with the default
`max_running_jobs = 1`:

1. Run A writes a 4-minute `free` job J.
2. A later run re-adds 10,000 chunks of a folder removed two days earlier.
3. The run preempts J (STO-165), so J is `queued`, therefore present, and the run's end writes
   nothing.
4. J then embeds all 10,000 by model call.

That is the "surprise multi-hour job" that D-010 and D-092 forbid, and M-2 of the marks review
was raised to close it. A chunk that a `dense`-off change orphans after the job was written
(TIR-025) is a second case of the same kind.

Fix (choose one):

1. **A cap (recommended; closes every case).** At step 4 the job records `count` (step 1's
   distinct count) with `bound`. The job stops after it has taken `count` index ids. If its
   selection is not empty at that point, it runs the write step and finishes `succeeded`. The new
   job's own class and consent then cover the rest. Test clause: a `free` job written for N
   chunks; N plus M chunks inside its bound later come to want a vector; the job embeds at most N
   and writes a next job whose estimate counts the rest.
2. **Exclusion by mark.** `index_changes` also marks an added chunk that becomes indexed again
   (one that had an `embeddings` row or a mark before). Step 1 then takes a wanting chunk only
   when it has no mark above `bound.mark_seq`. This leaves the `dense`-off case to a separate rule.

If the exception is kept instead, it narrows D-092. TIR-061 would then have to state it, and the
owner must agree.

## Should fix

**S-1 (untested rules that can make a job, or a chain of jobs, never end; 5.3 step 1 and the
write step's triggers).** Two rules have no test clause:

- "A chunk whose vector this job refused is not taken again by it" (checkpoint detail). Without
  it, a chunk whose vector is always refused (STO-100) makes the job loop forever.
- The empty-selection trigger "when chunks outside its bound want a vector or are marked". The
  write step's own count also includes ids inside the old bound, so without the trigger each job
  writes a successor that retries the refused chunk, without end.

Fix: add two test clauses to TIR-063.

1. With a model fake that always returns a non-finite vector for one chunk, the job calls the
   model for it once, finishes `succeeded` with the chunk wanting, and writes no next job when
   nothing outside its bound remains.
2. With a later chunk outside the bound, the job writes exactly one next job.

**S-2 (an approval between steps 3 and 4; 5.3 steps 3 to 5, OPS-089).** Step 3 records a pending
request, and `status` lists it at once. If a person runs `retrellys approve` before step 4
commits, OPS-089 finds no job and ends the request `failed` with `job_gone`. Step 4 then writes
the job `paused`, waiting on an `approval_id` whose request is already `failed`. `resume` recovers
it (OPS-017), but nothing says so, and `status` shows a paused job with a dead request.

Fix: add to step 5: "If the request is no longer `pending` after step 4 commits, the job waits as
after an expiry (OPS-089 table): `resume` asks again." Add a test.

**S-3 (over-strong idempotence claims; 5.3 step 1, step 4; ING-251 (2)).** Three sentences
promise more than the rules give:

- "a crash between the two repeats the write step, whose presence check makes it write nothing
  the second time";
- "A run resumed after a crash repeats the step and writes no second job";
- "so a run resumed after a crash writes no second job" (ING-251).

Each holds only when the first pass wrote a job that is still `queued` or `paused`. It fails in
two cases:

- With `max_running_jobs` above 1, the written job may be `running`, so it does not count, and a
  second, overlapping job is written. That is safe by "Bounded jobs", but it is a second job.
- After a crash between steps 3 and 4, or after `refused`, the repeat asks again. This leaves a
  second pending request beside the orphan one, as step 5 says.

Fix: "... writes no second job while the first is `queued` or `paused`".

**S-4 (where a `consent` request keeps its `job_id`; step 7, OPS-088, OPS-080).**
`pending_approvals` has no `job_id` column (spec 02 line 74). Step 7 says the request "names the
`job_id`" but not where. OPS-080 also returns the same id for an "identical pending request".
Whether `job_id` is part of the identity decides whether a repeat after a crash creates a new
request. Fix: "kind `consent` stores `corpus` and `job_id` in `parameters_json`; the identity of
OPS-080 includes `job_id`".

**S-5 (OPS-030 against step 7, M4).** OPS-030 says: "The job enqueue path ... refuse[s] a `paid`
or `delegated` job without a `consent_ref`". Step 7 now has every caller write such a job
`paused` through `enqueue`, with no `consent_ref` until approval (OPS-089). Fix: "The enqueue path
refuses such a job without a `consent_ref` unless it is written with `needs_consent`; the claim
refuses it always."

**S-6 (wording in spec 03).**

- ING-251 (2): "Its estimate counts the distinct chunks that want a vector or are marked". Spec 04
  counts "index ids" (chunks and indexable artifacts) "within the job's bound". Fix: "the distinct
  chunks and artifacts within its bound that ...".
- ING-031: "writes nothing except refreshed mtimes and ... the `embed` job". The write step may
  also write a pending approval and an audit event (OPS-032). Fix: add "and, for a long job, its
  consent request".

**S-7 (reading the bound; 5.3 "Bounded jobs", step 1).** "the highest `chunk_seq` given" names no
read: is it `sqlite_sequence` or `MAX(chunk_seq)`? Also, step 1 reads three values and a count
outside any transaction. Fix:

- Name the read, for example `ChunkRepo.max_chunk_seq()`, and add it to spec 04 section 15's
  needs row.
- Say that the bound and the count are read in one read transaction, so the estimate is the count
  of exactly that bound.

**S-8 (new rules with no test clause).** Add one clause each:

- STO-105: `coverage` returns the marked count.
- ING-253: the `sync` hint is shown with no `embed` job present, and not with a `queued` one.
- ING-012: two roots naming one folder, with other letter case on a case-folding file system or
  through a link, give one source. Say what is compared when `st_ino` is 0 (some network and FAT
  volumes on Windows): fall back to the resolved path.
- OPS-089: approving a `consent` request whose `job_id` has no row ends it `failed` with
  `job_gone` and creates no job.
- 5.3 step 3: a request from a job handler takes step 7 even with an elicitation-capable host.
- STO-124 (M3): `abort_build` leaves no mark of the space.
- OPS-134 and OPS-164: an import or a restore writes no `embed` job, and `status` shows the
  counts.

**S-9 (work waiting behind a paused job; ING-253).** A `paused` job is present to the write step
until a person acts, whether it waits on an expired approval or was deferred by the user (OPS-089
table). Every later run's end then writes nothing for the work outside its bound. ING-253 rightly
shows no `sync` hint, but it gives no hint at all. Fix: "When a `paused` `embed` job of the space
is present and chunks outside its bound want a vector or are marked, `status` names that job and
says the work waits for it to be resumed or cancelled."

## Checked and found sound

- **M-1 closed.** STO-093 now says the call marks the chunk in each space in the same
  transaction, and marks nothing with `dense` off. It agrees with section 5, TIR-025 and TIR-063.
- **M-2 closed in the main.** The bound (`chunk_seq`, `artifact_seq`, `mark_seq`) and the
  monotone ids keep later chunks, later artifacts and later marks out. A chunk embedded by the job
  and changed later gets a new mark above the bound, because `add` deleted the old one. A mark
  kept by step 5's hash guard keeps its `mark_seq` and is taken again, which is intended and was
  counted once. MF-2 is the one remaining gap.
- **M-3 closed.** A `running` job no longer counts as present, so a run that ends while an
  `embed` job runs always writes the next one, and no mark is stranded behind a finishing job.
  With the default `max_running_jobs = 1`, a running ingestion run preempts the `embed` job
  (STO-165), so the job is `queued` and present, and runs do not spawn duplicates. "No `cancel`
  pending" is redundant for `queued` and `paused` jobs, since STO-164 applies a cancel to them at
  once, but it is harmless.
- **Two bounded jobs of a space at once are safe.**
  - Vector rows: `add` replaces any row for the id (STO-109), and the transactions are serialised
    by `BEGIN IMMEDIATE`.
  - Mark deletion: step 5's hash re-check leaves out a vector of stale text, so a mark written
    after another job's `add` survives. A mark deleted by a vector that matches the current text
    is correctly deleted.
  - The only cost is duplicate model work on overlapping chunks, which 5.3 states.
- **M-4 closed** for a new job. STO-160's `job_id`, `consent_ref`, `wait_for` and `approval_id`
  are tested, including the `ValueError` with no row. Consent comes before the write and outside
  any transaction. The re-check and the write are one fenced transaction (STO-197 for the holder,
  unfenced `enqueue_in` for the process that turns `dense` on, which STO-160 allows). A request
  whose job was never written ends `failed` with `job_gone` (OPS-089, STO-032). OPS-032's order
  (event before enqueue) holds. MF-1 is the gap for a job that already exists.
- **Other callers of step 7.** These remain consistent:
  - ESC-081, ESC-112, ESC-115 and ESC-118: tier changes have no job, or the caller enqueues;
  - TIR-121, TIR-122, TIR-203 and TIR-232: the caller enqueues `paused` through STO-160;
  - COR-063 and CFL-043: no job;
  - EVL and MOD bake-offs: the caller enqueues.

  OPS-017 and OPS-033 are MF-1. OPS-030 is S-5.
- **M-5 closed.** The `dense`-on condition appears in 5.3, ING-251 (2), TIR-026 and TIR-028, and
  TIR-063 tests that the run's end writes no job with `dense` off.
- **Should-fix S-1 to S-11 of the marks review** are applied as the writer lists. Specifically:
  - S-2: distinct count;
  - S-3: marked count in `coverage`, OPS-134 and OPS-164;
  - S-4: marks in `retired` spaces, and `abort_build`;
  - S-5: the section 5 tests and OPS-101;
  - S-6: `OPS_APPROVAL_PENDING`;
  - S-7: a job handler takes step 7;
  - S-8: the phase map 5.1 row, at P3;
  - S-9: D-058 is in spec 04's header;
  - S-10: `ftp` and `ftps`;
  - S-11: wording.

  The origin and mode rows agree in TIR-007 and OPS-020.
- **Placement.** Spec 16 rows `STO 160-168`, `TIR 021-070` and `OPS 088-089`, 11.2 and the phase
  map sections 2, 3, 5, 5.1 and 5.2 agree with the text. P2 builds against `pick_embedder`,
  `estimate` and `request_consent` protocols, and P3 binds them.
- **In place.** Every changed file's header reads `2026-12-11 (CH-056)`. There is no dated
  history, no addendum and no placeholder. The open points are untouched apart from spec 15 open
  point 16, which was narrowed in place.

## Change in substance, by file (may each stay `approved`?)

| File | Assessment |
|---|---|
| 02 | Bounded marks reads, consent fields and marks in `retired` spaces clarify the marks decision and D-092. Stays `approved` once MF-1 is fixed |
| 03 | ING-251 (2) follows 5.3. ING-012's file identity makes ING-017's existing cross-reference true, so it is a clarification. Stays `approved` |
| 04 | Bounded jobs and the write step are the coordinator's reading of D-092 and OPS-032, inside the decision. Stays `approved` once MF-2 is fixed (option 1 or 2). Keeping the exception instead needs the owner, since it narrows D-092 |
| 13 | Step 7's "the caller writes the job" clarifies; OPS-089's `job_gone` extends an existing outcome. Stays `approved` once MF-1 is fixed |
| 15 | `ftp` and `ftps` complete SEC-093's existing claim. Stays `approved` |
| 16 and the phase map | Placement only. They stay `approved` (the phase map is a living plan) once MF-1's primitive is placed |

Not ready: 2 must-fix findings

## Audit (coordinator)

| Finding | Outcome |
|---|---|
| MF-1 | Confirmed. Fixed as proposed: `set_consent_wait` and `settle_consent`, compare-and-set primitives in STO-160, built in P3 with the approvals; spec 13 step 7 split into a new job and an existing job (CH-057) |
| MF-2 | Confirmed. Fixed as recommended, keeping D-092 whole: the `bound` records the `count` the job was estimated on, and the job takes no more, then runs the write step for the rest (CH-057). The writer added a `skip` list so a chunk whose vector is always refused cannot chain jobs without end; accepted |
| S-1 to S-9 | Fixed (CH-057) |


## Verification of CH-057

Scope: the uncommitted CH-057 edits to specs 02, 03, 04, 13 and 16 and to the phase map, read
with `git diff` against 70ce576. Sources: the CH-057 row and the writer's report
`docs/plans/reports/m1-p2-task-01-review-fixes-f.md`. The P2 plan is out of scope.

### Checks run again

| Command | Exit | Result |
|---|---|---|
| `uv run python tools/spec_check.py` | 0 | 1893 defined, no duplicates, 0 undefined; 396 ranges, 0 problems |
| `uv run python tools/doc_check.py decisions` | 0 | No output |
| `uv run python tools/doc_check.py open-items` | 0 | Listing only |
| `uv run pytest -q --suite docs --suite config --suite pipeline` | 1 | 947 passed, 1 failed: `test_m0_order_of_work__RDM_210` (P2 plan is a draft, as expected). There are no other failures |

### Findings

| Finding | Closed? | Notes |
|---|---|---|
| MF-1 | Closed, with one new contradiction (V-1) | STO-160 adds `set_consent_wait` and `settle_consent`. Each is a compare-and-set on `paused`, `consent` and the expected `approval_id`, callable from any process and returning whether it hit. Their test clauses fail with the compare-and-set removed: a stale id, a wrong `expected`, and every other state. Step 7 is split into a new job and an existing job. OPS-017, OPS-033, OPS-084 and OPS-089 use the primitives. `JobQueue`, section 21, spec 16's `STO 160-168` row and phase map section 5 (P2, P3) name them. The primitives are unfenced: they never match a `running` job, so they cannot race the holder's writes, which agrees with STO-197's list |
| MF-2 | Closed | `bound.count` is read in the same read transaction as the three limits. The allowance is counted from the checkpoint details across every run, and an id taken again after step 5 counts again. So the model is called for at most `count` ids, whatever comes to want a vector inside the bound later. TIR-061's claim now holds. The exception sentence is gone, and the cap test (`reuse_grace_hours = 0`, N plus M) fails without the cap |
| S-1 | Closed | Refused ids are left out of the same job, and the trigger covers an allowance used up or an empty selection. TIR-063 tests an always-refused vector: one model call, no next job, and exactly one next job when one later chunk exists |
| S-2 | Closed, apart from V-1 | Write step 6 re-reads the request after the commit and settles it. TIR-063 tests both orders of events. A step 6 compare-and-set that misses because the person decided after the commit is harmless |
| S-3 | Closed | Every idempotence claim is limited to a first job that is `queued` or `paused`. Step 5 says a repeat asks again |
| S-4 | Closed | OPS-088 stores `corpus`, `job_id`, the operation and the estimate in `parameters_json`, so OPS-080's identity includes the `job_id` |
| S-5 | Closed | OPS-030 accepts a job written with `needs_consent`, and the claim always refuses one without a `consent_ref`. The contract test is extended |
| S-6 | Closed | ING-251 (2) counts chunks and artifacts within the bound, capped. ING-031 names the consent request and the audit event |
| S-7 | Closed | `max_chunk_seq()` is `MAX(chunk_seq)`, or 0 when there are no chunks. A new chunk's `chunk_seq` is above `sqlite_sequence`, which is at least that maximum, so later chunks stay outside the bound even after the top row is deleted. The read appears in section 18 and in spec 04 section 15. It has no ID of its own, but TIR-063's "chunks committed after a job was written are not embedded by it" exercises it |
| S-8 | Closed | New test clauses: STO-105, STO-124 (M3), ING-012 (case, link, `st_ino` 0), ING-253, OPS-089 (no row; stale id; expiry then `resume`), OPS-134, OPS-164, and write step 3 (never elicits) |
| S-9 | Closed | ING-253 names a `paused` job that work waits behind, with a test. Phase map 5.1 places it in P5 |

**The writer's additions.**

- **`skip`.** It is needed with the cap; without it, S-1's chain is worse. Only the write step
  run by an `embed` job passes it, and any other caller retries the ids. TIR-063 tests both
  sides. One gap is V-2 below.
- **`max_chunk_seq()`.** Sound (see S-7).
- **Write step 6.** Sound apart from V-1.

### New must fix

**V-1. A compare-and-set miss on a denial or an expiry is told to end the request `failed` with
`job_gone`. That contradicts STO-032 and write step 6 with its TIR-063 test (OPS-089, STO-160,
OPS-084).**

The rule appears in two places:

- OPS-089: "The compare-and-set matches only a job still `paused` ... If it misses, because the
  job is no longer `paused`, waits on another request, or was never written ..., the request
  becomes `failed` with `job_gone`".
- STO-160: "Spec 13 calls them ..., and a miss there ends the request `failed` with `job_gone`".

Both sentences cover every outcome, so they also cover a denial and an expiry. Three things
conflict with that:

- **STO-032 forbids it.** A request moves to `failed` only from `pending`, so a request already
  written `denied` or `expired` cannot then become `failed`.
- **Write step 6 cannot cancel the job.** Take a request denied between steps 3 and 4. The
  denial's `settle_consent` misses, because no job exists yet. If the request then reads `failed`,
  step 6 takes the "another reason" branch and clears the job instead of cancelling it.
- **The tests would fail.** TIR-063's test ("a request denied there leaves the job `cancelled`")
  fails, and so does D-058.

An expiry that misses, because the job has asked again, has the same conflict with OPS-084.

Fix:

1. In OPS-089, write: "If an **approval's** compare-and-set misses ..., the request becomes
   `failed` with `job_gone` and a reservation the approval made is released. A denial or an expiry
   whose compare-and-set misses keeps its state (`denied`, `expired`) and changes no job."
2. In STO-160, write: "a miss on approval there ends the request `failed` with `job_gone`".
3. Add a test clause to OPS-089: denying a request whose `job_id` has no row leaves it `denied`.

### New should fix

**V-2 (a `skip`ped id whose text changes; spec 04 5.3, the write step).** An id in `skip` is
left out of every job in a chain that `embed` jobs write. It is left out even after its index
text changes, when a new vector might be accepted. While each job in the chain finds more work,
every ingestion run's end sees a job present and writes nothing. So the id waits until the chain
ends.

Fix (either):

- store `skip` as pairs of id and `index_text_sha256`, and take an id whose current hash differs;
  or
- drop an id from `skip` when it has a mark above the refusing job's `bound.mark_seq`.

Add a test: a refused chunk changed while a chain runs is retried by the next job in the chain.

### May each file stay `approved`?

| File | Assessment |
|---|---|
| 02 | The two primitives clarify MF-1 inside approved decisions (D-058, D-092, OPS-089). Stays `approved` once V-1's STO-160 sentence is fixed |
| 03 | Wording, tests and the paused-job note. Stays `approved` |
| 04 | The cap, `skip` and step 6 stay inside D-092 and D-058 as the coordinator decided. Stays `approved`; V-1 needs no change here, and V-2 is a should-fix |
| 13 | Step 7's split, the primitives' use and OPS-030's exception clarify. Stays `approved` once V-1 is fixed in OPS-089 |
| 16 and the phase map | Placement only. They stay `approved` |

Not ready: 1 must-fix finding

## Verification of CH-058

Scope: the CH-058 edits to specs 02, 03, 04 and 13 and to the phase map, read in their current
text. Sources: the CH-058 row and the writer's report
`docs/plans/reports/m1-p2-task-01-review-fixes-g.md`. The P2 plan is out of scope.

### Checks run again

| Command | Exit | Result |
|---|---|---|
| `uv run python tools/spec_check.py` | 0 | 1893 defined, no duplicates, 0 undefined; 396 ranges, 0 problems |
| `uv run python tools/doc_check.py decisions` | 0 | No output |
| `uv run python tools/doc_check.py open-items` | 0 | Listing only |
| `uv run pytest -q --suite docs --suite config --suite pipeline` | 1 | 947 passed, 1 failed: `test_m0_order_of_work__RDM_210` (P2 plan is a draft, as expected). There are no other failures |

### Findings

| Finding | Closed? | Notes |
|---|---|---|
| V-1 | Closed | OPS-089 limits `job_gone` to an approval's compare-and-set miss. A denial or an expiry that misses keeps `denied` or `expired` and changes no job, which agrees with STO-032. STO-160 says the same. Write step 6's "denied" branch is now reachable, and TIR-063's "a request denied there leaves the job `cancelled`" agrees with it. New OPS-089 test: denying a request whose job has no row leaves it `denied` and creates no job |
| V-2 | Closed | A `skip` entry stores the `max_mark_seq()` read in the refusing transaction. An id is held out only while it has no mark in the space above that value. This is sound for three reasons: `mark_seq` comes from one `AUTOINCREMENT` sequence, so the order holds across spaces; a refusal deletes the id's mark (STO-109); and a later change of index text marks the id again while `dense` is on (TIR-025). The same rule applies inside the refusing job, the write step's count and the `skip` passed on. The new TIR-063 clause (a refused chunk changed while a chain runs is re-embedded by the next job) fails with the rule removed |

**ING-290's consent (FR-03).** It stays inside D-092. D-092 already says a `cpu-heavy` job over
the ask line asks first, and ING-290 previously only stated the estimate, so the clause brings
ING-290 into line with the decision. The rest agrees with the CH-056 and CH-057 text:

- The order (fix the `job_id`, ask outside any transaction, write through STO-160) matches spec
  13 step 7 for a new job, which now names this caller.
- The OPS-020 row (`user_call`, or `system`; `one_off`) is in place. TIR-007's table rightly does
  not list it.
- `pending` writes the job `paused` with `needs_consent`, `wait_for = cost` and the `approval_id`,
  approved through OPS-089. `refused` writes no job.
- The four tests (`approved_told`, `pending`, refusal, `free`) each fail if their rule is broken.
- MST-035 reads as in every other elicited consent: the call waits only for a person's answer
  (spec 13 step 6), not for work.

**Phase map.** Both changes are consistent with the specs:

- **Section 2:** P2's needs now say `mark_reembed` and the mark reads are built in P2, as the 5.1
  rows say. `redact_url` is the name spec 15 uses.
- **P3 and 5.1:** P3's "From P2" line and the 5.1 ING-290 row place the real consent path in P3,
  with a `ConsentGate` fake in P2.

### New must fix

None.

### New should fix

**W-1 (the same embedding time can be shown in two consent requests; ING-290, ING-251 (2)).**
On a first run, ING-290's estimate uses "the bytes to read and the embedding rate of the hardware
timing results (MOD-064)". But the embedding is done by the separate end-of-run `embed` job
(ING-251 (2), spec 04 5.3), which is classed and asked about on its own. So a person can approve
a two-hour run whose estimate includes the embedding time, then get a second request for that
embedding. The rules do not contradict each other, since OPS-032 makes each approval cover its
own job, but the screen double-counts.

Fix (either):

- base ING-290's estimate on reading, parsing and chunking only, and have the run's screen say
  that embedding follows as its own job, with its own estimate;
- or state on ING-290's screen that the embedding part is asked for again by the `embed` job.

**W-2 (wording; ING-290).** "carrying the answer's `consent_ref`" should read "with the answer's
`consent_ref` when it has one", as spec 04 step 4 says. Step 1's `approved_told` writes no
record (spec 13 section 4).

### May each file stay `approved`?

| File | Assessment |
|---|---|
| 02 | V-1 wording. Stays `approved` |
| 03 | ING-290's consent applies D-092, which the owner already decided, to an existing `cpu-heavy` class. That is a clarification inside the decision, so the file stays `approved`; tell the owner that ingestion runs over the ask line now ask first |
| 04 | V-2 is inside the bounded-job mechanism the coordinator decided. Stays `approved` |
| 13 | V-1, step 7's caller list and the OPS-020 row. Stays `approved` |
| 16 | Unchanged by CH-058. Stays `approved` |
| Phase map | Placement and names. Stays `approved` |

Ready for approval

## Audit of the CH-058 verification (coordinator)

| Finding | Outcome |
|---|---|
| W-1 | Deferred to P3, which binds the first-run estimate (`estimate`, MOD-064): the kickoff's deferred findings hold it, with its exit test (the first-run consent of an ingestion run shows no embedding time that the end-of-run `embed` job asks for again) |
| W-2 | Fixed (CH-059) |
