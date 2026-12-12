# Spec review: re-embed marks and the `cpu-heavy` consent in M1 (CH-054, CH-055)

Scope: the uncommitted edits since commit 7925aae to `docs/specs/01`, `02`, `03`, `04`, `13`,
`15`, `16` and `docs/plans/2026-11-29-m1-phases.md`, read with `git diff 7925aae`; change rows
CH-054 and CH-055; the writer's report `docs/plans/reports/m1-p2-task-01-review-fixes-d.md`.
They answer `docs/specs/reviews/p2-planning-review-fixes-recheck.md` and carry two owner
decisions of 2026-12-11: durable re-embed marks consumed by one `embed` job per space, and the
`cpu-heavy` case of approval kind `consent` in M1 (P3). The P2 plan is out of scope.

## Checks run

| Command | Exit | Result |
|---|---|---|
| `uv run python tools/spec_check.py` | 0 | 1893 defined, no duplicates, 0 undefined; 396 ranges, 0 problems |
| `uv run python tools/doc_check.py decisions` | 0 | No output |
| `uv run python tools/doc_check.py open-items` | 0 | Listing only; spec 04 lists open points 9, 12 and 14 |
| `uv run pytest -q --suite docs --suite config --suite pipeline` | 1 | 947 passed, 1 failed: `test_m0_order_of_work__RDM_210` ("the plan is not approved ('Status: Draft, in plan review')"). That is the expected failure while the P2 plan is a draft |
| Golden vectors (spec 03 section 4), `python3 -I -c` with stdlib `json` and `hashlib`, run at the caller's request | 0 | All three values match (details below) |

**Golden vectors (MF-4): verified.** I hashed the two JSON strings exactly as the spec writes
them, cut from the file. I also rebuilt them from the slot rules (`sort_keys`, separators `,`
and `:`, `ensure_ascii=False`, `disabled` sorted by code point, `reason` left out).

| Value | Spec | Recomputed |
|---|---|---|
| `secret_rules` array | `92f1f935…8442` | `92f1f935e32df2a30e6525029ac3bf85663706d77d432098c40df01bfb588442` (the bytes hold U+00DF as itself) |
| `processing` array, `1.15` | `d48c2124…cbaa` | `d48c2124496acd8057962a36ebb741629b0ca1b79c911619307a51469b60cbaa` |
| `processing` array, integer `2` written `2.0` | `5445c6d0…768a` | `5445c6d036bb5d15f6b2183fc66e66a67d7e9b46acbe4a81f238dfc7fc46768a` |

Both arrays follow the slot rules. The `options` object has exactly three keys, sorted. Their
types match the new "JSON type" column and spec 12: `heading_size_ratio` is `number` and becomes
a JSON float; `secrets.mode` is an enum and becomes a string; `tags.path_rules` is a list and
becomes an array. Each `toggles` key is the full name and holds a resolved string. Python's
`json.dumps(2)` writes `2`, so the encoder must convert a float-typed key before encoding. The
spec says so ("with `.0` for a whole value ... even when it was configured as a whole number"),
and the third vector catches an encoder that does not. The JSON types in the `options` table
match spec 12 lines 274 to 307 (for example `.base64_min` and `.hex_min` are `number`, so float).

**Remaining traces of the held design in living documents.** No spec, phase map, rule or agent
file names `held` as a pause reason, `append_in`, `release_in`, `reembed_chunk_ids`, set consent
or spec 04 open point 16. Two spec passages still describe the old "re-embed list" (findings
M-1 and S-1). Outside the specs:

- The code comments in `src/retrellysrag/tiers/indexing.py` (line 91),
  `ingest/propagate.py` (line 892) and `ingest/commit.py` (line 73) describe the old design.
- `tests/tiers/test_indexing.py:953` asserts `delta.jobs == ("embed",)` for a delta that has
  only `reembed`, against TIR-026.
- The P2 plan uses the old design throughout. It is out of scope; the coordinator knows.

## Must fix

### M-1. STO-093 still says the re-embed list lives in job parameters and that storage keeps no table for it

Spec 02, STO-093 (not edited): "Storage keeps no table for that **re-embed list**: it lives in
the parameters of an `embed` job that the same transaction inserts or extends (TIR-063,
STO-160), so the list commits with the change and no window remains between the commit and the
enqueue; the chunk's old vector keeps serving until the job replaces it (STO-109)."

This now contradicts spec 02 section 5 ("Re-embed marks", table `reembed_marks`), TIR-025 and
TIR-063. STO-093 is an approved requirement in P1's done set. An implementer of P2 who reads it
would build the removed design.

Fix: replace that sentence with: "The same call marks the chunk for re-embedding in each space
whose `state` is `active` or `building` (`reembed_marks`, section 5, Re-embed marks; TIR-063), so
the mark commits with the change; the chunk's old vector keeps serving until it is replaced
(STO-109)."

### M-2. A queued, consented or running `embed` job takes on any amount of later work with no new class, estimate or consent (5.3 end-of-run step 1; ING-251 (2); D-010, D-092, OPS-032, master 6.3)

5.3, the end-of-run `embed` job, step 1: "With none, or while an `embed` job for the space is
`queued`, `running` or `paused` (any `pause_reason`, a job waiting for consent included), write
nothing: that job's step 1 selects the same chunks." ING-251 (2) says the same.

Because marks are not job parameters, an existing `embed` job embeds every wanting and marked
chunk it finds, whatever its stored class and estimate. Two cases:

- **A small `free` job.** A run writes a `free` `queued` job estimated at 1 minute. Before it
  runs (ingestion outranks it, STO-165), the next run marks 100,000 chunks. That run's end
  finds the queued job and writes nothing. The `free` job then runs for hours. Master 6.3 says a
  `free` job has "no long processing". D-010 says "no surprise multi-hour ... jobs". D-092 says
  a job over 30 minutes "asks first".
- **A consented job.** A `cpu-heavy` job is approved at a 40-minute estimate. Later runs add
  hours of marks before it finishes. The job does all of it under the first approval. OPS-032,
  as edited here, says: "An approval covers only the job and estimate shown." OPS-033's overrun
  check covers `paid` and `delegated` only.

For wanting chunks this gap predates CH-054. But the new text states it as the rule, and it now
carries every re-embed. TIR-063's test ("no end-of-run job is written while an `embed` job of the
space is `queued` or `paused`") would lock it in.

Fix (choose one; the choice touches D-092's reading, so the owner may want to confirm):

1. **Bound each job to what it was classed for.** Write into the job's parameters, at step 4, a
   selection bound. This is the highest `chunk_seq` and the newest `marked_at` it was estimated
   over. Step 1 of the job selects only marks with `marked_at` at or before that bound and
   wanting chunks with `chunk_seq` at or below it. The end-of-run step 1 then counts only work
   outside every present job's bound, and writes a new job for that remainder, with its own
   class and consent. `marked_at` already records the first mark, which suits this.
2. **Re-class in place.** In step 4's fenced transaction, a present `queued` job whose stored
   estimate covers fewer chunks than step 1 now counts is re-estimated. If the class and the
   consent band stay the same, update its `estimate_json`. If not, cancel it in the same
   transaction and write a new job through steps 2 to 4. For a `running` job, the job pauses
   itself with `wait_for = cost` once its remaining work passes its approved estimate by
   `budgets.consent.overrun_factor`, as OPS-033 does for money.

Add a test either way. A `free` job is queued; the next run adds marks estimated over 30
minutes; the run ends; no job then embeds those marks without the D-092 question.

### M-3. A `running` `embed` job that is about to finish strands the run's marks (5.3 end-of-run steps 1 and 4; ING-251 (2))

Step 1 skips the write while an `embed` job of the space is `running`. 5.3 step 5 says
`data.worker.max_running_jobs` may be above 1. Here is the order of events:

1. The embed job's last selection finds nothing.
2. The ingestion run commits a mark.
3. The run's end-of-run transaction sees the embed job `running` and writes nothing.
4. The embed job calls `finish` and `succeeds`.

The mark now has no job. Nothing writes one until another ingestion run ends. That breaks
TIR-063's "the next `embed` job of the space takes them up" in practice. The same holds for a
`running` job with `control = 'cancel'` pending: the run's new marks wait behind a job the user
already cancelled. With the default of 1 running job this cannot happen, but the spec allows
more.

Fix: in 5.3 step 5, or in a new step 6, state: "The job succeeds only in a transaction that
first selects again as step 1 does and finds nothing; otherwise it runs another unit." Both
transactions are `BEGIN IMMEDIATE`, so either the end-of-run check sees the job finished, or
the job sees the mark. In step 1, count a job whose `control` is `cancel` as absent. Add a test
with `max_running_jobs = 2`: a mark committed between the embed job's last selection and its
`finish` is embedded by some job, without another ingestion run.

### M-4. No storage path writes `wait_for`, `approval_id` or `consent_ref` for the consent-waiting end-of-run job, and who enqueues it is stated twice (STO-160; 5.3 step 4; TIR-007; spec 13 section 4 step 7; OPS-089)

The new STO-160 signature is `enqueue_in(txn, kind, parameters, cost_class, priority,
estimate, not_before, needs_consent, deferred)`. A job enqueued with `needs_consent` is
"`paused` with `pause_reason = 'consent'`" and nothing more. OPS-089 says such a job has "a
`wait_for` ... and the `approval_id` of its request". TIR-007 says "the job carries the returned
`consent_ref`". TIR-063's M1 test asserts "`wait_for = cost` and the `approval_id` of a pending
approval of kind `consent`". The removed `release_in` was the only primitive the spec gave for
those columns. `JobQueue` lists none now, and `src/retrellysrag/storage/jobs.py` sets
`wait_for` only to null.

There are also two writers:

- Spec 13 section 4 step 7 says `request_consent` itself will "enqueue it `paused` with
  `pause_reason = consent` and its `wait_for` and `approval_id` set".
- 5.3 step 4 says the holder writes the job in its own fenced transaction after re-checking
  ("Any other answer is applied as TIR-007 states").

If `request_consent` enqueues, the re-check and the write are not one transaction for the
pending case. If the holder enqueues, the pending approval row exists before its job. When the
re-check then finds another `embed` job and writes nothing, that approval is left `pending`
with no job. It shows in `status` and asks the user about work that will never exist.

Fix:

- Give both enqueue forms `consent_ref`, `wait_for` and `approval_id` arguments (null by
  default; `wait_for` and `approval_id` allowed only with `needs_consent`), with a test.
- Say in 5.3 step 4 and in spec 13 step 7 that for a job written inside a holder's transaction,
  `request_consent` records the approval and the caller writes the job. Fix the `job_id` before
  both writes (`new_id`) so the approval can name it.
- When step 4's re-check writes nothing, the caller sets the pending request `failed` with
  `job_gone` (STO-032).
- Update the `JobQueue` row in spec 02 section 18 and the STO-160 row of spec 16 to match.

### M-5. The end-of-run job is written while `index.dense` is off (5.3 end-of-run; ING-251 (2); against TIR-025, TIR-026, TIR-028)

The end-of-run procedure runs "for each space whose `state` is `active` or `building`". It
writes a job when the space has "chunks wanting a vector (STO-105) or marked chunks". There is
no dense condition. A corpus that turned `index.dense` off keeps its `active` space. TIR-025
then orphans the vectors of every changed chunk, which makes those chunks "wanting". So the run's
end writes an `embed` job while dense is off.

This contradicts TIR-025 ("the `embed` job that TIR-028 enqueues when dense is turned on again
embeds its current index text") and TIR-026 ("names `embed` when `index.dense` is on"). The job
would spend CPU on a switch the user turned off. TIR-063's dense-off test does not check for it.

Fix: in 5.3 open the end-of-run procedure with "When `index.dense` is on, at the end of ...".
Add the same condition to ING-251 (2). Add to TIR-063's dense-off test: "and the run's end
writes no `embed` job".

## Should fix

**S-1 (spec 04 section 7.1, prefix contract table, row "Afterwards").** "The lease holder
replaces the chunk's keyword row and adds the chunk to the re-embed list (STO-093, TIR-063,
TIR-125)". Fix: "... and marks the chunk for re-embedding (TIR-063, TIR-125)".

**S-2 (double counting; 5.3 end-of-run step 1, embed step 1, TIR-061).**
`mark_reembed` marks any `changed` indexed chunk, including one with no non-orphan row in the
space. So a chunk can be both wanting and marked: a wanting chunk whose header changes, or a
marked chunk later orphaned by a change with dense off. "Count the chunks wanting a vector ...
and the marked chunks" counts it twice. That inflates the estimate and can move the job over the
5-minute or 30-minute line. Fix: "count the distinct index ids that want a vector or are
marked". In embed step 1, write "each chunk once". Optionally have `mark_reembed` skip an id with
no non-orphan row in that space.

**S-3 (marks are invisible, and only an ingestion run's end consumes them; D-022 "coverage
shown").** `coverage` (STO-105), `status` and `corpus_info` report no count of marks. After a
cancelled or failed `embed` job, a failed or cancelled run, a denied consent, a restore (OPS-164
cancels live jobs and the restored database has none) or an import (OPS-103, OPS-134), stale
vectors serve with nothing to tell the user. Only the next ingestion run's end writes a job.
Fix: add `marked` to `coverage(fingerprint)` and show it with ING-253's counts. In OPS-164 (and
OPS-140 for import) add "and the `embed` job of spec 04 5.3 for each space with wanting or marked
chunks, classed as there". Say in TIR-063 which events write the next `embed` job: the end of an
ingestion run, dense turned on (TIR-028), restore and import.

**S-4 (retired spaces and M3 rollback; STO-118, STO-124, `abort_build`).** `mark_reembed` writes
only for `active` and `building` spaces, and nothing deletes a space's marks when it is retired.
A retired space keeps old marks that nothing reads. A chunk changed while the space is retired
gets no mark there. After `reopen_space` (STO-118) and `activate_space`, that chunk's stale
vector serves with no mark: STO-124's check counts it as covered, and no scan finds it (2.4,
"never by a scan"). `abort_build` is not said to delete marks. Fix: for M3, either mark
`retired` spaces too (one more row per change, cheap), or add an open point owned by M3
planning. State that `abort_build` deletes the space's marks as STO-107 does.

**S-5 (untested rules of section 5, Re-embed marks).** No test clause covers:

- `copy_vector` deleting the mark (named in section 5 and phase map 5.1 against STO-102, while
  STO-102's text is unchanged);
- `marked` returning id order and paging by `after`;
- `count_marked`;
- `unmark`;
- the drop of marks with `include_vectors = false`.

Fix: add these clauses to STO-109's test, or give the block its own ID in a range outside P1's
done set. Add an export test to spec 13 section 8.

**S-6 (the pending case reports nothing; TIR-061, 5.3 step 4).** Only `approved_told` puts a
notice in the run report (`TIR_EMBED_QUEUED`). On `pending`, TIR-007's `TIR_LAZY_WORK_PENDING`
is for lazy work, and this origin's mode is `eager`. Fix: "On `pending` the run's report carries
`OPS_APPROVAL_PENDING` with the `approval_id` and the estimate."

**S-7 (elicitation from the worker; 5.3 step 3).** `request_consent` runs at the end of a run
inside the worker, which has no host session. Step 6 (elicitation, waiting up to
`data.approvals.elicit_timeout_s`) cannot happen there, or would hold the run and its lease
while it waits. Fix: "A request made by the worker has no elicitation channel and takes step 7
(MST-133)." Or say how the worker reaches the host.

**S-8 (phase placement of ING-251's consent clause; phase map section 5).** ING-251 is a P2
requirement. P2 depends on P1 and I1 only. Its clause (2) needs:

- the stored timing (MOD-064 and MOD-066, P3);
- `request_consent` and the `cpu-heavy` kind `consent` (P3, CH-055);
- TIR-007 and TIR-061 (P4).

No split row says so, so a P2 test of ING-251 would rest on later phases. This is older than
CH-054. Fix: add a row to phase map 5.1: "ING-251 (P2) | The end-of-run job's class from the
stored timing and its consent through TIR-007 | P4". In P2, test the `free` path with a fake
estimate.

**S-9 (spec 04 header).** D-058 was removed from "observes", but TIR-063's test relies on it
("whose denial cancels it with its marks kept"). Fix: keep D-058 in the observes list.

**S-10 (SEC-093 protocol list).** The fixed `never` list names `file`, `git`, `ssh`, `http`,
`https` and `ext`. git's curl transport also accepts `ftp` and `ftps`. A hostile
`protocol.ftp.allow=always` with an `ftp` promisor remote would allow a network fetch, though not
code execution. Fix: add `ftp` and `ftps`, or say why they are left out.

**S-11 (ING-251 (2) wording).** "for each space" should read "for each space whose `state` is
`active` or `building`", as 5.3 says.

## Checked and found sound

- **No window between a change and its mark.** `index_changes` writes the mark in the
  caller's document transaction (TIR-025, TIR-063, ING-251 (1)). TIR-063's test checks both the
  commit and the rollback. A kill after the commit leaves the mark, and the resumed run's end
  writes the job.
- **Upsert rule.** `INSERT ... SELECT ... WHERE NOT EXISTS` inside `BEGIN IMMEDIATE` keeps one
  row and the first `marked_at` with no `REPLACE` and no upsert, as
  `.claude/rules/python.md` requires. `reembed_marks` has no guard triggers.
- **Deletion paths:**
  - `add`, whether it writes or refuses (STO-109);
  - `copy_vector`;
  - unindexing (STO-103);
  - space deletion (STO-107);
  - `unmark`.

  Each runs in the event's transaction. Step 5's hash re-check keeps a mark whose chunk changed
  while its batch was embedding, which makes the one-row rule safe.
- **Cancelled or failed `embed` job.** Its marks stay, since they are not job parameters.
  Spec 04 open point 16 is settled in the body and removed, its number is listed as used, and
  the CH-054 row records the question and the answer.
- **Fencing.** Marks are holder content writes (STO-053), so the fence of STO-197 applies.
  `enqueue_in` runs inside the fenced transaction. A presence check and a write in one
  transaction make a resumed run idempotent (the recheck's S-2).
- **Visibility.** `reembed_marks` is outside the visible set (STO-151). The change that writes a
  mark raises the epoch for its own reason.
- **Export and snapshots.** Marks travel with the vectors, and `include_vectors = false` drops
  both (spec 02 section 5, spec 13 section 8). A stale vector never travels without its mark.
- **`cpu-heavy` consent in M1 (CH-055).** These texts agree:
  - spec 13 step 7;
  - OPS-088;
  - OPS-089 and its table (no re-check and no reservation for `cpu-heavy`);
  - spec 13 section 19;
  - spec 16 row `OPS 088-089` and 11.2;
  - TIR-007;
  - phase map 5.2.

  The parts left in M4 are named consistently. Every other part TIR-063's consent test needs is
  M1:
  - step 7;
  - kind `consent` for `cpu-heavy`;
  - `retrellys approve` (PLG 215-267);
  - OPS-032's audit event (OPS 001-032);
  - OPS-083's compare-and-set.

  TIR-063 is P4, after P3. Under RDM-201 the move needs no owner sign-off: the M1 "A user can"
  sentence already has "approve gated actions at a terminal". The owner decided it anyway.
- **Recheck MF-5 to MF-7 and S-1, S-3, S-4, S-7 to S-15** hold as written. Points to note:
  - ING-352's new `sync` text and test.
  - SEC-093's per-protocol `never` and the `protocol.ssh.allow=always` clause in both tests.
  - STO-288's clause in row `STO 285-300`.
  - STO-168's `finish(job_id, state, result, report)`, read after `unit_details`.
  - ING-295's omitted spans.
  - The code-point sort.
  - The narrowing of open point 16 in spec 15.
  - SEC-301's version-bound override.
  - The spec 01 column.
- **Headers.** Every changed spec's "Last changed" reads `2026-12-11 (CH-054)` or
  `(CH-055)`. No dated history, addendum or settled open point remains in a body.

## Change in substance, by file (may each stay `approved`?)

| File | Beyond the owner's decisions (D-114 to D-116, 2026-12-10/11)? |
|---|---|
| 01 | No: wording (the recheck's S-1) |
| 02 | Carries the marks decision. STO-160's `needs_consent` (S-7) and STO-168's reading order (S-10) clarify approved requirements; the M0 code already has `needs_consent` and `finish(..., report)`. Stays `approved` once M-1 and M-4 are fixed |
| 03 | Marks decision. Golden vectors and JSON types clarify D-114. ING-352 states what a new `sync` does (the owner is told the streak's documents are skipped `previously_failed`). ING-295's omitted spans clarify. Stays `approved` once M-5 is fixed in ING-251 |
| 04 | Marks decision and CH-055. Beyond the decision, as the writer says: step 5's hash re-check, wanting-before-marked order, the `prefix` job's end-of-run origin (`system`/`one_off`) and `TIR_EMBED_QUEUED`. All sit inside the decision's mechanism. M-2's fix may need the owner, since it sets how D-092 binds a job whose work grows after it is classed |
| 13 | CH-055 is the owner's decision. Removing the set consent follows the marks decision |
| 15 | SEC-093's per-protocol policy makes an existing claim true (clarification). SEC-301's "a new override is added only by an owner decision" and the version bound go a little beyond D-116's text. Both are restrictive; tell the owner |
| 16 | Placement for CH-055 and the STO-288 row fix (RDM-003). No "A user can" or exit change (RDM-201) |
| Phase map | Placement only; add S-8's row |

Not ready: 5 must-fix findings

## Audit (coordinator)

| Finding | Outcome |
|---|---|
| MF-1, MF-5 | Fixed as proposed (CH-056) |
| MF-2 | Confirmed. Coordinator's choice, inside D-092 and OPS-032: an `embed` job is bounded to the set it was estimated on (`bound` in its parameters), so its class, estimate and consent cover exactly what it does (CH-056) |
| MF-3 | Fixed with MF-2: a `running` job no longer counts as present; a job with `cancel` pending counts as absent; two bounded jobs of a space are safe (5.3 "Bounded jobs") (CH-056) |
| MF-4 | Fixed: the write step reads, estimates, asks consent outside any transaction, then writes the job with the consent fields through `enqueue_in`; a request whose job is never written ends `failed` with `job_gone`; spec 13 step 7 has every caller write its own job (CH-056) |
| Should-fix | All applied (CH-056) |
| SEC-301 override rule | Kept as written; the owner is told it is stricter than D-116 states (a new override is an owner decision; an override binds one version) |

