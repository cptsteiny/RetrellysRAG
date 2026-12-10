# Spec review: M1 I1 close clarifications to spec 02 (and the spec 16 risk row)

Reviewer: spec-reviewer. Date: 2026-12-10.
Files: `docs/specs/02-storage.md` (STO-055, STO-111, STO-116, STO-301, section 12 Heartbeat
paragraph, open points 6 and 8) and `docs/specs/16-roadmap.md` (section 3 risk table), as
uncommitted edits in the working tree (`git diff docs/specs/`), cited as CH-040.
Question: are the edits clarifications inside approved requirements, so spec 02 stays
`approved`; is every sentence true against the evidence (rows Q-1, Q-2, Q-4 of
`docs/plans/reviews/m1-i1-open-questions.md`), the decision log, the master spec and the
rest of spec 02; are they worded per the conventions; is the open-point numbering kept.

Checks run (exit codes): `uv run python tools/spec_check.py` 0; `uv run python
tools/doc_check.py decisions` 0; `uv run python tools/doc_check.py open-items` 0 (spec 02
lists points 8, 10, 13, 15, 19, 21, 22); `uv run pytest -q --suite docs --suite config
--suite pipeline` 0 (948 passed).

## What changed

| Place | Edit |
|---|---|
| Spec 02 header | Last changed `2026-12-10 (CH-040)` |
| STO-055 | New "Known limit" sentence: a lease holder stopped inside a registry write keeps the write lock; other registry writes, a step-5 takeover included, end in `STO_DB_BUSY` after the busy budget |
| STO-111 | New sentence: the hosted matrix saw the 32-byte write torn on every system and the `seq` protocol never accepted a mixed read |
| STO-116 | New sentence: the hosted matrix measured both branches (Windows kept, warning, retried; POSIX removed, reader keeps pages) |
| Heartbeat paragraph | New sentence pointing to the STO-055 limit |
| STO-301 | `dbstat` present in uv-managed SQLite 3.54.1 on all six hosted jobs; estimated branch kept, tested through a stubbed probe |
| Open points | Point 6 deleted; point 8 retitled "Unmeasured figures." and loses its `dbstat` sentences |
| Spec 16 risk row | "untested ... spec 02 open point 6" becomes "(STO-111, STO-116, STO-193); ... is now measured on all three systems" |

## Verdict on the question

The substance stays inside the approved requirements and no decision is touched. D-029
("if it exits another takes over") holds: the limit only delays a takeover until the stopped
holder resumes or dies. STO-055's busy budget, STO-190 step 5 and STO-197's fence are
unchanged; the limit is a consequence of SQLite's one-writer rule plus STO-055, not a new
rule. The STO-111, STO-116 and STO-301 sentences record measurements that match the
evidence (Q-1: `word_regressions 0`, `out_of_range 0`, torn reads on every job, `mixed 0`;
the STO-116 test passed on all three systems; Q-2: `probe dbstat present: True (sqlite
3.54.1)` on all six jobs). The open-point rule is kept: point 6 is removed and its number is
not reused; point 8 keeps its number and its remaining content.

Spec 02 may stay `approved` once the three must-fix findings are done. M3 is a wording
fix of a sentence that is not true as written, not a change of behaviour.

## Findings

### Must fix

**M1. CH-040 does not exist.** The spec 02 header and four sentences cite `(CH-040)`, but
`docs/changes.md` ends at CH-039 and is not modified in the working tree. The CH row is
also where the question and answer of a settled open point are recorded (spec rule), and
the only place the CI run numbers behind the new measured sentences (run 48490085197 and
the two before it) would be named. Fix: add the CH-040 row in the same commit, listing
both spec files and the code comments of S6; Change: open points 6 and 8 (`dbstat` part)
settled by the hosted matrix, STO-055 and Heartbeat known limit, spec 16 risk row
repointed; Why: Q-1, Q-2, Q-4 of `docs/plans/reviews/m1-i1-open-questions.md` and this
review.

**M2. Spec 16 header "Last changed" not updated.** `docs/specs/16-roadmap.md` line 6 still
reads `2026-12-09 (CH-037)` while its risk row is edited. Rule: "When you change a spec
file: set 'Last changed' in its header". Fix: `2026-12-10 (CH-040)`, then run the `docs`
suite again (the roadmap snapshot test reads this file).

**M3. STO-055 known limit and the Heartbeat sentence overstate the outcome.** STO-055 now
says that while the holder is stopped "every other registry write ... ends in
`STO_DB_BUSY` after the busy budget and succeeds once the holder resumes or dies"; the
Heartbeat paragraph says "other registry writes end in `STO_DB_BUSY` meanwhile". Three
parts are not true as written:
1. A write ends in `STO_DB_BUSY` only if the stop outlasts that write's own wait. A stop of
   a few seconds (the same paragraph says "a stall of a few seconds costs nothing") lets
   the waiting write commit without any error.
2. The write that raised `STO_DB_BUSY` does not later succeed; a later attempt does (a
   retry, the job's busy requeue, or the next election poll).
3. Not every registry write waits the busy budget: the heartbeat "is retried within the
   interval", and acquire step 6's busy failure "is retried at each heartbeat interval".
   So "after the busy budget" is wrong for those writes.

Fix (STO-055): "**Known limit:** a process stopped inside a write to `registry.db` (most
often a lease holder in its heartbeat; stopped by a signal or a debugger, or in a frozen
container) keeps SQLite's write lock until it resumes or dies. Meanwhile no other registry
write commits, a takeover at acquire step 5 included: each waits as its own rule says
(the busy budget for an ordinary write) and, if the stop outlasts that wait, ends in
`STO_DB_BUSY`; a later attempt succeeds once the holder resumes or dies. ...". Fix
(Heartbeat): "... it keeps the registry's write lock until it resumes or dies, and no other
registry write commits meanwhile (STO-055)."

### Should fix

**S1. "a paused virtual machine" contradicts the sentence's own reasoning.** The same
sentence says a system sleep "stops every process together and opens no such gap". STO-013
refuses network file systems (UNC, `nfs`, `cifs`, `9p`, any `fuse` type: "WAL needs one
host"), so every process that shares a data home runs on one host; pausing the virtual
machine stops the contenders too, exactly like a sleep. The case that does open the gap is
a frozen container (`docker pause`, the cgroup freezer) sharing a local bind mount with
processes outside it, which Q-4 also names. Fix: replace "or in a paused virtual machine"
with "or in a frozen container", and say "a system sleep or a paused virtual machine stops
every process together".

**S2. The limit's scope is narrower than the mechanism, and its reach is not named.**
(a) Any process stopped inside any write transaction keeps that database's write lock; the
corpus case is already tested by STO-195 (b) and delays the successor's fence raise at
acquire step 6. Naming only registry writes by a lease holder can be read as "corpus writes
are unaffected" and "a CLI process inside `create_corpus` cannot do this". (b)
`registry.db` is shared by every corpus in the data home (section 3), so the limit stalls
the lease writes of every corpus, which Q-4 states and the sentence does not. (c) A stop
longer than `data.worker.lapse_s` blocks every healthy holder's heartbeat for that long
(and its STO-198 renewal), so when the lock frees, a waiting contender's step 5 can win the
registry lock before a healthy holder's heartbeat and take its lease (safe by the fence,
but a lease change the sentence does not prepare the reader for). Fix: name `registry.db`
as shared by every corpus; add "a stop inside a corpus write delays that corpus's writes
the same way (STO-195)"; and either state (c) in one clause or record in the CH row that it
was considered and left as a consequence of STO-198 and step 5.

**S3. STO-116 now states a logged warning that no requirement asks for.** "on Windows a
mapped generation is kept, a warning is logged and the removal is retried later". Neither
STO-116 nor STO-282 requires a warning for a kept vector generation (STO-282 reports kept
originals only). The code does log one (`vecfile.py` line 1481) and the test asserts it
(`test_vecfile.py` line 914), but writing it into the requirement adds an obligation, which
a clarification should not. Fix: drop "a warning is logged", or, if the warning is wanted
as behaviour, state it as part of the rule (not of the measurement) and note it in the CH
row as a clarification the owner is told about.

**S4. STO-301 pins a perishable version and job count.** "present in the uv-managed SQLite
(3.54.1) on all six hosted test jobs". The removed text said 3.53.1; the version moves with
each uv Python build, and the job count with the CI matrix (D-112, RDM-225). The sentence
becomes false without anyone touching the spec. Fix: "The uv-managed SQLite builds of the
hosted test matrix have `dbstat` (CH-040, where the measured version is recorded); the
estimated branch stays and is tested through a stubbed probe." Keep the version in the CH
row.

**S5. STO-111's new sentence does not answer the question point 6 (a) asked and is vague.**
Point 6 (a) asked whether a mapped reader sees the three publishing writes in order. The
evidence answers it (`word_regressions 0`, `out_of_range 0` on all six jobs), but the
sentence says only that the 32-byte write was torn, which STO-111 already says from M0.
"measured the same on every system" has no clear referent, and "which is why this odd/even
`seq` protocol exists" is narrative (the preceding sentences already give the reason).
Fix: "On the hosted test matrix (three systems, Python 3.12 and 3.13) a concurrent mapped
reader saw the 32-byte write torn on every system, never saw an 8-byte value torn or a
counter go back, and the protocol accepted no mixed read (CH-040)."

**S6. Code comments still cite the removed or changed open points.** Spec rule: "A living
document or code comment that cites the removed point is changed to cite the requirement or
section that holds the answer". `tests/storage/test_vecfile.py` line 506 says "(open point
6 (a))"; `tests/storage/test_usage.py` line 288 says "(open point 8)" for the `dbstat`
branch, which point 8 no longer covers. Q-1 and Q-2 both list these repoints as part of the
carry. Fix: change them to STO-111 and STO-301 in the same commit (and list them in the
CH-040 row). The frozen P1 plan and the M0 plan keep their citations.

**S7. Spec 16 risk row reads as history.** "... is now measured on all three systems":
"now" marks a change over time, which the in-place rule keeps out of the body. The row also
reads oddly as a risk ("differs ... ; ... is measured"). Fix: "File-lock and mapped-file
behaviour differs by operating system (STO-111, STO-116, STO-193; the mapped-file
behaviour is measured on all three systems)".

### Nits

**N1. Two forms of "Known limit".** Section 12 Busy jobs writes "**Known limit** (D-110):";
STO-055 writes "**Known limit:**" with the reason at the end. Use one form, for example
"**Known limit** (CH-040):".

**N2. Step reference.** STO-055 cites "a step-5 takeover (STO-190)"; step 5 belongs to the
Acquire procedure in section 12, and the rest of the file says "acquire step 5" or "acquire
step 6". Use "acquire step 5".

**N3. STO-116 repeats itself.** The new sentence restates the two sentences before it (POSIX
unlink succeeds and mappers keep their pages; Windows sharing error, retried, never forced).
A shorter form: "The hosted test matrix measured both branches on all three systems
(CH-040)." It also omits that the Windows reader keeps its pages, which the test checks on
both branches (line 918).

**N4. Exposure clause covers only the heartbeat.** "the heartbeat write is one short
`UPDATE`, so the exposure is small" is right for the frequent case, but the limit names any
registry write (acquire, release, the `holds_os_lock` update). Fine if S2's rewording says
"most often in its heartbeat".

## Counts

Must fix: 3 (M1 to M3). Should fix: 7 (S1 to S7). Nits: 4 (N1 to N4).

Not ready: 3 must-fix findings

## Audit (coordinator)

| Finding | Outcome |
|---|---|
| M1 | Fixed: CH-040 row added with the edits, recording SQLite 3.54.1 on all six hosted jobs (S4) and S2 (c) as considered |
| M2, M3 | Fixed in the spec files, the report's wording used |
| S1 to S5, S7 | Fixed in the spec files |
| S6 | Fixed: `tests/storage/test_vecfile.py` and `tests/storage/test_usage.py` comments name STO-111 and STO-301 |
| S2 (c) | Not stated in the spec: a contender taking a stopped holder's lease once the lock frees is the existing consequence of STO-198 and acquire step 5; recorded in CH-040 |
| N1 to N4 | Fixed |

No must-fix finding remains; spec 02 and spec 16 stay `approved` (clarifications inside approved requirements). The owner is told at the close.
