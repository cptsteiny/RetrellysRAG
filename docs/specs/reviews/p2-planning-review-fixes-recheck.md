# Spec re-review: fixes to the two M1 P2 planning reviews (CH-050 to CH-053)

Scope: the uncommitted edits since `f85ed11` to specs 00, 01, 02, 03, 04, 13, 15 and 16
and the M1 phase map, read with `git diff f85ed11 -- docs/specs docs/plans/2026-11-29-m1-phases.md`.
Also read: rows CH-050 to CH-053, D-115 and D-116; the two reviews being fixed
(`03-01-p2-planning-clarifications.md`, `02-04-12-13-15-16-p2-planning-clarifications.md`);
D-010, D-050, D-058, D-092, D-101, D-103, D-114; master 6.3, MST-110, MST-126, MST-127;
STO-053, STO-161, STO-164, STO-165, STO-197; TIR-007 and its origin table, TIR-028;
MOD-064, MOD-066; spec 13 section 4, OPS-015 to OPS-017, OPS-020, OPS-032, OPS-042,
OPS-088, OPS-089 and section 21; SEC-045, SEC-063, SEC-073; ING-002, ING-015, ING-030 to
ING-033, ING-046, ING-081, ING-100, ING-132, ING-207; spec 12's key types; spec 16 section
11 and RDM-003, RDM-201; the phase map sections 5, 5.1, 5.2; the P2 plan's choices 3, 10
and 12.

## Checks run

| Command | Exit | Result |
|---|---|---|
| `uv run python tools/spec_check.py` | 0 | 1893 defined, no duplicates, 0 undefined; 396 ranges, 0 problems |
| `uv run python tools/doc_check.py decisions` | 0 | no problem |
| `uv run python tools/doc_check.py open-items` | 0 | lists spec 15 open point 16 among the open items |
| `uv run pytest -q --suite docs --suite config --suite pipeline` | 1 | 947 passed, 1 failed: `test_m0_order_of_work__RDM_210` ("the plan is not approved", the P2 plan's draft status), as expected |

## Status of each earlier must-fix

| Earlier finding | Holds? | Notes |
|---|---|---|
| 03-01 M-1 (MST-126 lacks `options`) | Yes | MST-126 now names "the ingestion settings that change stored output (spec 03 section 4)" and "Spec 03 section 4 fixes its bytes (D-114)". Spec 01's `processing_fingerprint` column still gives the old list (S-1) |
| 03-01 M-2 (slots without bytes) | Partly | Every slot now has a JSON form, and `secret_rules_fingerprint` is defined and cited the same way by SEC-064, ING-093 and spec 02's `ingest_skips`. Two gaps remain: the golden vector states no expected value, and the integer or float choice for "number" keys is not fixed (MF-4) |
| 03-01 M-3 (ING-295 report flushes) | Yes | The batch is the `record:<b>` checkpoint; spans go to the checkpoint detail; the report holds aggregates and the last 20 `[CAL]` batches; STO-162 (`unit_details`) and STO-168 support it. Two clarity gaps (S-5, S-6) |
| 02-...-16 M1 (re-embed job declared `free`) | Partly | The hold and release meets D-010, D-092 and D-050 for the release itself. The coordinator's "a user's resume of a held job" reopens the same hole (MF-1); the release's order of consent and transaction cannot be built as written (MF-2); the set consent's approval kind is placed in M4 (MF-3) |
| 02-...-16 M2 (STO-160 consent pause optional) | Yes | "Every enqueue form ... starts a job whose cost class needs consent `paused` with `pause_reason = 'consent'`", "When both apply the reason is `consent`", with a test clause that fails if the rule breaks. "Needs consent" is undefined at storage level (S-9) |
| 02-...-16 M3 (spec 16 rows and 11.2) | Partly | Row `STO 160-168` and 11.2 now list every M1 part of spec 02 section 21. STO-288's part sits in the wrong row (MF-7) |
| 02-...-16 M4 (SEC-093 execution paths) | Partly | The flags, the M1 command set (`ls-files`, `config --get`), the strict `config` form, the M7 exit test and open point 16 are in place. The claim that `protocol.allow=never` covers git before 2.45 is wrong (MF-6) |

## Must fix

### MF-1. A user's resume of a held re-embed job runs it `free`, with no estimate (STO-160, spec 04 5.3 "A user's resume", OPS-017)

Text, spec 04 5.3: "A user's `resume` of a held job before the release (OPS-015) is allowed and
queues it at once: the user's explicit action stands in for the notice." TIR-063's test: "a held
job the user resumes before the end of the run is `queued` at once with the class it was written
with". The class it was written with is `free`, and the job has "no estimate until its release"
(5.3, "Written held").

What is wrong:

- Master 6.3 makes a job `cpu-heavy` when it is "expected to run longer than 5 minutes". A
  5,000-id job runs 5 to 10 minutes with a small transformer and hours with the mid-size models
  D-033 allows. Queued `free`, it takes no `cpu-heavy` slot (D-050; STO-161 skips the slot for
  a non-`cpu-heavy` job), and D-092's question above 30 minutes is never asked. A resume is not
  that question: it shows no time estimate, and D-092 asks for one.
- TIR-028 requires "an estimate before it runs"; the resumed job has none.
- This is the defect the earlier M1 finding reported, reached through a different door. It is
  the coordinator's addition (CH-051, "coordinator (a user's resume of a held job)"), not the
  owner's hold-and-release decision.
- Held jobs left by a failed or cancelled run stay held "until the next run's release" (ING-352,
  5.3 Release (1)). If no run follows, resume is the user's only way out, so it is the likely
  path.

Fix, one of:

1. (Recommended) `resume` of a `held` job returns `OPS_RESUME_BLOCKED` with the reason "released
   at the end of the run that wrote it" (OPS-017; drop "`deferred` and `held`" there; drop
   STO-160's "a user's `resume` (STO-164)" exit from the hold; drop the 5.3 row "A user's resume"
   and the matching TIR-063 and STO-160 test clauses). Close the gap by adding a release
   trigger: the holder releases, through the same rule, every held job whose writer is final,
   at lease acquire (`on_acquire`, spec 02) and at the end of any run. Record the writer in
   `parent_job_id`.
2. Keep resume, but let it release that job alone through the release rule: read its estimate
   (MOD-066, no model call), set `cost_class` and `estimate_json`, then `free` → `queued`;
   `cpu-heavy` within `budgets.consent.cpu_heavy_ask_minutes` → `queued` with the estimate
   shown; above → the consent path of OPS-017 (`pending`). Because resume is an any-process
   control (STO-053) and `release_in` is holder-only, say who writes the class. This widens
   STO-053, so it needs the owner.

Either way this is a change in substance beyond the owner's decisions, so it goes to the owner.

### MF-2. The release cannot be built as written: consent request against the transaction, and the end-of-run `embed` job (spec 04 5.3 Release (4); STO-160 `release_in`, `enqueue_in`; ING-251 (2))

Text, 5.3 Release: "one consent is requested for the space, naming ... the set of job ids it
releases (the space's held re-embed jobs and its end-of-run `embed` job) ... while the consent is
pending each job of the set waits with `wait_for = 'cost'` and the request's `approval_id`
(`release_in`, STO-160) ... The outcome is applied in one fenced transaction of the lease holder
(`release_in`, STO-160; the end-of-run `embed` job through `enqueue_in` in the same
transaction)".

What is wrong:

- `release_in` takes `approval_id` and `consent_ref`, so `request_consent` must run before the
  transaction. But the request must name the end-of-run `embed` job, which only exists once
  `enqueue_in` runs inside the transaction. The order is circular.
- `enqueue_in(txn, kind, parameters, cost_class, priority, estimate, not_before)` has no
  `wait_for`, `approval_id` or `consent_ref`. The end-of-run job, started `paused` with
  `consent` (STO-160), therefore breaks OPS-089's invariant ("a `wait_for` ... and the
  `approval_id` of its request"), and an approval of the set cannot find it ("the jobs of the
  set still `paused` with that `approval_id`", OPS-089).
- If the set is computed before the transaction, a user's cancel or resume between the two (any
  process, STO-053) changes it. The request then names jobs `release_in` skips, and the
  estimate shown is wrong (OPS-032: "An approval covers only ... the estimate shown").
- `request_consent` step 6 waits for an elicitation answer up to
  `data.approvals.elicit_timeout_s`. Nothing says that the wait happens outside the write
  transaction, and holding `BEGIN IMMEDIATE` through it would block every corpus writer.
- Step 7 of spec 13's procedure "enqueue[s] it `paused`". Here the jobs already exist, and
  nothing says that step 7 is replaced by `release_in`.

Fix: write the release as ordered steps in 5.3, and mirror them in ING-251 (2) and STO-160:

1. In one fenced transaction: compute the set and the total from the rows; set each held job's
   class and estimate (`release_in`); write the end-of-run `embed` job (`enqueue_in`); for
   `free`, and for `cpu-heavy` within the ask line, set `queued`; above the line set every job
   of the set `paused` with `consent`, `wait_for = 'cost'` and a null `approval_id`. Commit.
2. Outside any transaction, call `request_consent` once, with the committed set's ids and total.
   This replaces step 7's enqueue.
3. Apply the answer in a second fenced transaction. An approval queues the jobs of the set still
   waiting, with `consent_ref`. A pending answer writes `approval_id` and `consent_ref` (if
   any) on each job still waiting. A refusal cancels them (D-058).

Give `enqueue_in` the `wait_for` argument, or apply step 3 to the end-of-run job too, and add a
test clause for a cancel between steps 1 and 3.

### MF-3. The set consent's M1 tests need an approval kind placed in M4 (TIR-063, OPS-088, OPS-089, spec 13 section 21, phase map 5.2)

TIR-063's test, an M1 test (spec 04 section 21 places the release in M1), says: "on a host
without elicitation, waits with `wait_for = 'cost'` and the request's `approval_id`; an
approval queues exactly that set and a refusal cancels it; when the user cancels one job of the
set while the request is pending, the request stays pending ...". The pending approvals behind
this belong to two specs that place them later:

- Spec 13 section 21 places in M1 only "pending approvals of kinds `tool_call` and `download`
  ... (OPS-089 rows for those kinds)". It places in M4 "the approval kinds `consent` and
  `cloud_permission` (OPS-088, OPS-089)".
- The phase map 5.2 agrees: "OPS-088, OPS-089 | Approval kinds `consent` and `cloud_permission`
  (M4)".
- OPS-088 defines kind `consent` as "a `paid` or `delegated` job waiting `paused`". A
  `cpu-heavy` job is not among them, although step 7 records a pending approval for one (D-092).

The new OPS-089 set rules and the TIR-063 test therefore rest on a kind that no M1 spec
delivers.

Fix: place the `cpu-heavy` case of kind `consent` (`wait_for = cost`, no reservation) in M1.
- Widen OPS-088 to "a `paid`, `delegated` or `cpu-heavy` job".
- Spec 13 section 21 M1 row: add the `consent` rows of OPS-089 for `cpu-heavy` and for a set.
- Spec 16 rows and 11.2 (OPS-088 and OPS-089 as parts).
- Phase map 5.2: split the OPS-088 and OPS-089 row.

This changes what M1 delivers to users (`retrellys approve` for a long embed), so RDM-201 needs
the owner. The alternative is to leave the pending path to M4 and, in M1, refuse a release above
the line (the jobs stay held, with a notice). That also needs the owner.

### MF-4. The golden vector states no expected value, and "number" keys have no fixed JSON type (spec 03 section 4, ING-045; D-114)

Text: "The test computes both fingerprints from these inputs and compares each with a hex value
written in the test". And: "An integer setting is written as a JSON integer; a float setting as
a JSON number ... with `.0` for a whole value ... even when it was configured as a whole number."

What is wrong:

- The spec does not state the expected hex value or the expected bytes. An implementer who gets
  the encoding wrong writes the hex value their code produced, and the test passes with D-114
  broken (D-112 (7)). The earlier M-2 fix asked for "a stated hex value".
- The vector's `options` holds three keys. The `options` rule says "Every key of the table is in
  `options` from M1", so for a `pdf` version about twenty keys are present. Nothing says whether
  the test feeds the encoder these slot values directly or builds them from configuration.
- Spec 12 types every numeric key as `number` (for example `ingest.pdf.strip_running_headers`,
  `.heading_size_ratio` is "bool, number"). Nothing says which `options` keys are integers and
  which are floats, so `ingest.pdf.heading_size_ratio = 2` may be written `2` or `2.0`. That is
  a byte difference, and it stales every PDF version.

Fix:

- Say that the test passes the slot values below to the encoder directly (`options` is exactly
  these three keys). Write the expected compact JSON of both arrays in the spec, and have the test
  assert the bytes and then the hashes. The arrays as the rules give them:
  - `["secret_rules","1",[{"path_glob":"docs/Straße/*","regex":null,"rule":null,"value_sha256":null}],["secret.entropy","secret.jwt"],[]]`
  - `["processing","pypdfium2","4.30.0",{"ingest.special.figures_describe":"off","ingest.special.figures_extract":"off","ingest.special.formulas":"off","ingest.special.ocr":"off","ingest.special.tables":"on"},{"ingest.pdf.heading_size_ratio":1.15,"ingest.secrets.mode":"mask","ingest.tags.path_rules":[]},"1.0+0a1b2c3d","tok@0000000000000000000000000000000000000000000000000000000000000000","<S>","1"]`,
    where `<S>` is the hex of the first.

  Then add both hex values, computed once by the writer.
- Add a column "JSON type" to the `options` table, saying integer, float, boolean, string or
  list for each key, or name the float keys (`ingest.pdf.heading_size_ratio`,
  `ingest.ocr.min_confidence`, ...) in the number rule. Add a golden case with a whole-valued
  float.

### MF-5. ING-352: "a new `sync` resumes from the job's checkpoints" describes a mechanism that does not exist

Text: "after 25 `[CAL]` consecutive documents fail with it, the job ends `failed` with it: the
documents already committed stay committed, held re-embed jobs stay held until the next run's
release (ING-251), and a new `sync` resumes from the job's checkpoints".

What is wrong:

- A new `sync` is a new job with a new `job_id`, and checkpoints are rows of the job that wrote
  them (STO-162: "On resume the runner skips completed `unit_key`s", for the same job). No
  requirement lets one job read another's checkpoints. An implementer would either invent that
  mechanism or fail the clause.
- What a new sync really does is not stated. It skips committed documents by hash (ING-030,
  ING-031). It skips the 25 dead-lettered ones as `previously_failed` unless `retry_failed` is
  set (ING-046). The owner should know that second effect when agreeing to the streak rule.

Fix: replace the clause with: "... and a new `sync` skips the documents already committed as
unchanged (ING-030) and processes the rest; the documents of the streak are skipped
`previously_failed` unless `retry_failed` is set (ING-046)". Add a test clause for it.

### MF-6. SEC-093: `protocol.allow=never` does not stop the transport on git before 2.45

Text: "`GIT_NO_LAZY_FETCH=1` (git 2.45 and later; `protocol.allow=never` covers older
versions)", and "The `-c` overrides win over anything the system, global or repository
configuration sets."

What is wrong: git reads `protocol.allow` as the default policy only "for all protocols which
don't explicitly have a policy (`protocol.<name>.allow`)" (git-config documentation). A hostile
repository or global configuration that sets `protocol.ssh.allow=always` overrides the
command-line default for `ssh`. A lazy fetch in a partial clone then starts the transport and
`core.sshCommand`. The second sentence is true for each key on its own, but not for this pair.
SEC-093's M7 exit test sets a promisor remote with a scripted `core.sshCommand` and does not set
`protocol.ssh.allow`, so it would pass with the protection broken (D-112 (7)). M1 is not exposed,
since only `ls-files` and `config --get` run, but the text states a protection that does not
exist.

Fix:
- Add the fixed arguments `-c protocol.<name>.allow=never` for `file`, `git`, `ssh`, `http`,
  `https` and `ext`.
- Reword the claim: "`-c protocol.allow=never` with a `never` for each named protocol covers
  older versions; a repository's custom remote helper needs `git-remote-<name>` on `PATH` and is
  checked in M7".
- Add `protocol.ssh.allow=always` in the repository configuration to the M7 exit test, and to the
  M1 argument check.

### MF-7. Spec 16: STO-288's M1 part sits in the wrong row (RDM-003; 11.2)

Row `| STO | 170 | 281 | M0 | ... STO-191's busy hold, STO-288's `STO_DB_READONLY`, ...` names
STO-288, which lies outside 170-281. STO-288 falls in row `| STO | 285 | 300 | M0 | repair;
copy primitive |`, which says no `parts`. Section 11.2 lists STO-288 and states "its map row says
`parts`", which is not true of that row.

Fix: move the clause to row `STO 285-300`: "repair; copy primitive (parts: STO-288's
`STO_DB_READONLY` is M1)". Delete it from row `STO 170-281`.

## Should fix

### Hold and release

**S-1 (spec 01, DAT `processing_fingerprint` column, line 61).** The column still reads "Parser
and version, special-object toggles, chunker version, chunk-sizing tokenizer, and the secret and
injection rule sets ...". It omits the ingestion settings that MST-126 now names. Fix: "...,
special-object toggles, the ingestion settings that change stored output, ... (MST-126; bytes in
spec 03 section 4)".

**S-2 (release idempotency; 5.3 Release, ING-251 (2)).** Nothing ties the release to the
transaction that finishes the run (STO-168), and the release is not a checkpoint unit. Suppose
the holder dies after the release commits and before the finish. On resume no job is held, but
an end-of-run `embed` job left `paused` for consent is not `queued`. So ING-251's "enqueued when
no `embed` job without a re-embed list is queued" writes a second job and asks a second consent.
Fix: make the release a checkpoint unit (`release:<space>`, STO-162), or write it in the
finishing transaction. Also count a `paused` `consent` `embed` job as present in ING-251's
condition.

**S-3 (TIR-007 origin table, OPS-020).** The release calls `request_consent`, but no row of
TIR-007's table or OPS-020's gives its `origin` and `mode`. OPS-020 says "Every caller ... sets
the `origin` and `mode` of the table above". The gap predates these edits (the end-of-run
`cpu-heavy` `embed`), but the release now relies on it in M1. Fix: add a row such as "Release of
held re-embed jobs and the end-of-run `embed` job (5.3, ING-251) | `ingestion_handoff` |
`lazy`", or `system` / `one_off`, in both tables.

**S-4 (the release's notice and the no-timing case).** "released to `queued` with a notice" and
TIR-063's test "`queued` and `cpu-heavy` with a notice" name no notice code and no place for it.
Is it the ingestion run report's `notices`, with the estimate (MST-014)? Step (2) uses "the
stored timing (MOD-064 ...)" and does not say what happens before the timing run exists
(MOD-066's `basis` `unmeasured`). Fix: name the code and the place. State the no-timing case,
for example "with no stored timing the estimate is MOD-066's, `basis` shown".

**S-5 (OPS-089 table and expiry of a set request).** The `consent` (`cost`) row still reads
"request `done` with the `job_id`". The expiry cell reads "the job stays `paused`, `approval_id`
cleared ...; `resume` asks again". Under OPS-017 a resume then asks for one job's own estimate,
which can fall under the ask line and split the set. Fix: "`done` with the `job_id`s"; "for a
set, `resume` of any job asks again for every job of the set still waiting, with their total".

**S-6 (a failed or cancelled run's held jobs).** ING-352 and 5.3 Release (1) leave such jobs held
"until the next run's release", and the old vectors keep serving. Nothing says what the user sees
or that this can last indefinitely. Fix: tied to MF-1; state the release trigger. At least, say
that OPS-011 counts them under `held`.

**S-7 (STO-160 "a job whose cost class needs consent").** Storage does not know D-092's
30-minute line. So "needs consent" cannot be decided inside `enqueue` and `enqueue_in`, and the
test clause has no fixed input. Fix: "a job the caller marks as needing consent (`paid` or
`delegated`, or `cpu-heavy` whose `request_consent` returned `pending`)", or give both forms a
`needs_consent` argument.

### Processing fingerprint

**S-8 (`disabled` order).** "sorted, each once" does not say by what. Fix: "sorted by Unicode code
point".

### ING-295, STO-162, STO-168

**S-9 (ING-001's test source).** "ING-001's test reads the spans from the checkpoint detail
(`unit_detail`, STO-162)". But STO-162 deletes checkpoints when the job succeeds, so a test of a
finished run finds no detail. Fix: "... from the checkpoint detail of a running or stopped job, or
from the report's spans of the last batches for a run of at most 20 batches".

**S-10 (who builds the report inside the finishing transaction).** STO-168: "That transaction
reads the job's unit details ... before it deletes any checkpoint". `finish` has no stated way to
receive a report built from data read inside its own transaction. Fix: state the interface, for
example `finish(job_id, state, build_report)` with `build_report(details) -> dict` called inside
the transaction. Or say that the caller reads `unit_details` first and then calls `finish`, which
is safe because only the holder writes a running job's checkpoints. Update the `JobQueue` row.

**S-11 (spans of earlier units across a crash).** A document's `acquire` and `parse` spans come
from earlier units (`doc:<n>:acquired`, plan choice 3), possibly in a process that crashed. ING-295
writes them only in the `record:<b>` detail. Fix: say that a span not observed by the current
process is omitted, or carry each span in its own unit's detail.

### SEC-093 and SEC-301

**S-12 (open point 16 against the M7 exit test).** Option 3 ("run `status` only with
`--untracked-files=no --ignore-submodules=all` and state the filters as a known limit") would
fail SEC-093's M7 exit test, which sets a clean filter and expects no marker file. Also "SEC-093's
M7 exit test decides between them": a test checks a choice, it does not make one. Fix: drop
option 3, or say that choosing it rewrites the exit test. Write "M7 planning decides; the exit
test checks the choice".

**S-13 (`GIT_NO_LAZY_FETCH` version).** "git 2.45 and later" is unsourced; the variable may date
from 2.44. Fix: check git's release notes and cite them, or write "the git versions that
support it".

**S-14 (SEC-301 override scope).** "A package that declares neither passes only through a
reviewed per-package licence override ... that names the version it was checked at". This does
not say what happens when the locked version moves past the named one. It also lets a later
package in by "review" alone, while D-116 is an owner decision for `pypdfium2`. Fix: "The override
applies only while the locked version equals the one named; a new version fails as unknown until
the override is reviewed again. A new override is added only by an owner decision, as for bundled
libraries."

### Housekeeping

**S-15 (spec 16 header).** "Last changed | 2026-12-10 (CH-051)", but CH-052 also changed spec 16
(row `SEC 300-305`, 11.2). Fix: `2026-12-10 (CH-052)`.

## Checked and found sound

- Fencing and any-process writes. `append_in` and `release_in` are holder-only fenced writes:
  STO-160 says so, and STO-197 lists them. `enqueue_in`'s held write runs in the holder's
  fenced document transaction. A user's `resume`, `pause` and `cancel` stay STO-053 controls.
- Concurrency. `append_in`'s `WHERE ... state = 'paused' AND pause_reason = 'held'` and
  `release_in`'s "skips any other job" handle a concurrent resume, cancel or release without a
  race.
- Recovery. STO-166 leaves held jobs alone, since they are `paused`, not `running`. The claim
  (STO-161) takes only `queued` jobs. A crashed run's held jobs are counted by the resumed run's
  release ("every held re-embed job of the corpus").
- The `held` reason. It is written only by `enqueue_in` for a re-embed `embed` job, and `enqueue`
  refuses it. A user pause records `deferred` (STO-164, OPS-015) and is never released. The
  rules agree across STO-160, STO-164, the spec 02 job-table note, spec 13 section 3, OPS-017,
  ING-251, 5.3 and TIR-063, and each has a test clause that fails if its rule breaks.
- Cancel during a pending set consent. OPS-089 and 5.3 agree, and D-058 holds: a denial cancels
  the jobs still waiting, and work already committed is kept.
- TIR-026 now names no `embed` for a `reembed`-only delta. TIR-061, TIR-063 and TIR-125 cite 5.3.
  Spec 04 open point 15 was removed with its answer in the body; "Numbers 1 to 8, 10, 11, 13 and
  15 were used". Open point 16 holds only the cancelled-job question.
- The fingerprint array matches D-114 slot for slot, written as D-101 writes identifiers. The
  allow-list keys (`path_glob`, `regex`, `rule`, `value_sha256`) and the extra-rule keys
  (`group`, `id`, `regex`) match SEC-063, and absent keys are `null` as D-103 has it.
  `rules_version` is SEC-073's `secret_rules_version`. The resolved `toggles` match 9.1's
  value sets and ING-132. SEC-064, ING-093 and spec 02's `ingest_skips.rules_fingerprint` all
  cite `secret_rules_fingerprint`.
- The `options` table: the column is "Applies to"; the OCR row is split, with `image`; the
  `git_file` cell is fixed; and a sentence declares the table part of the encoding.
- ING-017, ING-019, ING-060, ING-063, ING-093, ING-115, ING-274, ING-292 and `document_remove`
  take the earlier should-fix wording. Spec 03 section 21's phase paragraph is now a pointer.
- Spec 01's value rules, the not-verified list and DAT-031 are internally consistent.
- Spec 16 row `STO 160-168`, row `STO 033-072` (STO-055) and 11.2 match spec 02 section 21's
  list, apart from MF-7. `SEC 001-111`, `SEC 300-305`, 11.2, spec 15 section 22 (M1 and M7) and
  phase map 5 and 5.2 agree on SEC-093 and SEC-301. The phase map moved STO-160, STO-162 and
  STO-167 to section 5 (earlier S10) and added STO-055/191, STO-164, STO-168, STO-197 and STO-288.
- SEC-301 matches D-115 (`CNRI-Python` on the allow-list; `regex` named with its CNRI part) and
  D-116 (`pypdfium2` and `Pillow` among the bundling dependencies; licence texts in a release
  bundle; the override for `pypdfium2`).
- In place. No dated history in any body; CH citations end their sentences. "Last changed" is
  correct on every file except spec 16 (S-15). Open-point numbers are kept and none is reused.

## Change in substance, by file

| File | Beyond the owner's decisions and clarifications? | Can it stay `approved` once the must-fixes are closed? |
|---|---|---|
| 00 | No. MST-126 carries D-114 | Yes |
| 01 | No. Clarifications inside D-016. "A file system that refuses the metadata kind is no metadata present" was one of the earlier review's two options; tell the owner with the P2 points | Yes |
| 02 | Yes, in part. The hold, `release_in` and `held` carry the owner's hold-and-release decision. Two parts are the coordinator's: the set fields of `release_in` (the set consent, CH-053) and the held-job exit through a user's `resume` (MF-1). STO-162, STO-168 and STO-251 are clarifications | Only after the owner agrees to the set consent and to MF-1's answer |
| 03 | Mostly no. D-114, the owner's hold and release, and the owner's 25-document streak; ING-017's refusal with `ING_SOURCE_INVALID` and ING-295's smaller report clarify approved requirements. MF-4 and MF-5 are open | Yes, once MF-4 and MF-5 are fixed; tell the owner of MF-5's `previously_failed` effect |
| 04 | Yes, in part. Hold and release are the owner's. The set consent (one approval over several jobs) and the user's resume of a held job are the coordinator's | Only after the owner agrees (MF-1, MF-2, MF-3) |
| 13 | Yes. OPS-032 changes from "An approval covers only the job" to a named set, and OPS-089 gains set rules; OPS-017 adds `held` | No, until the owner agrees to the set consent and MF-1 and MF-3 are settled |
| 15 | Mostly no. SEC-301 carries D-115 and D-116. SEC-093's flags, the M1 command set and open point 16 are hardening inside SEC-093's aim, and refusing commands M1 never runs changes no user-visible behaviour. SEC-301's general override for "a package that declares neither" goes a little beyond D-116 (S-14) | Yes, once MF-6 is fixed |
| 16 and phase map | No. Placement bookkeeping (RDM-201: no user-visible change). MF-3's fix would change what M1 delivers and needs the owner | Yes, once MF-7 is fixed |

Not ready: 7 must-fix findings

## Audit (coordinator)

| Finding | Outcome |
|---|---|
| MF-1, MF-2, S-2, S-5, S-6 | Confirmed. Second fix round on the re-embed release found new must-fix findings, so no third patch: the invariant (a stale vector is never lost track of; nothing re-embeds long without D-010/D-092's notice or consent; no write transaction waits on a person) was taken to the owner, who chose durable marks consumed by one `embed` job per space (owner, 2026-12-11). The held-job machinery is removed (CH-054) |
| MF-3 | Confirmed; older than P2. Taken to the owner, who placed the `cpu-heavy` case of approval kind `consent` in M1 at P3 (owner, 2026-12-11; CH-055) |
| MF-4 | Fixed: the golden vectors' expected JSON and hex values are in spec 03 section 4, with a whole-valued float case and the `options` table's JSON types (CH-054) |
| MF-5 | Fixed as proposed; the owner is told that the streak's documents are skipped `previously_failed` until `retry_failed` (CH-054) |
| MF-6, MF-7 | Fixed as proposed (CH-054) |
| S-1, S-3, S-4, S-7 to S-15 | Fixed (CH-054); S-4's notice is `TIR_EMBED_QUEUED` |
| Approval status | Specs 00, 01, 03, 15 and 16 and the phase map carry clarifications and the owner's decisions; specs 02, 04 and 13 no longer carry the coordinator's set consent or held-job resume rule, which were removed with the held design. Every file stays `approved` |

