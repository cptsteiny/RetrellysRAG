# Spec review: M1 P2 planning clarifications to specs 02, 04, 12, 13, 15 and 16

Scope: the uncommitted in-place edits CH-045 (specs 02 and 04), CH-047 (specs 12, 15 and 16)
and CH-049 (spec 13, OPS-103), read with `git diff -- docs/specs/`, the writers' reports
`docs/plans/reports/m1-p2-task-01-spec02-04.md` and `m1-p2-task-01-spec12-15-16.md`, plan
`docs/plans/2026-12-10-m1-p2-ingestion.md` (choices 1 to 4, 10, 11, 16, 17; Task 1), plan review
`docs/plans/reviews/m1-p2-plan-review.md`, phase map sections 5, 5.1 and 5.2, and spec 03 as
revised (CH-044; read for consistency only). Also checked: the three repointed code comments
(`ingest/commit.py`, `ingest/propagate.py`, `tiers/indexing.py`).

Checks run (read-only):

| Command | Exit | Result |
|---|---|---|
| `uv run python tools/spec_check.py` | 0 | 1,893 defined, 0 duplicates, 0 undefined, 396 ranges, 0 problems |
| `uv run python tools/doc_check.py decisions` | 0 | no problem |
| `uv run python tools/doc_check.py open-items` | 0 | spec 04 points 9, 12, 14, 15; spec 02 points 8, 10, 13, 15, 21, 22 |
| `uv run pytest -q --suite docs --suite config --suite pipeline` | 1 | 947 passed, 1 failed: `test_m0_order_of_work__RDM_210` (the P2 plan's status is still `Draft, in plan review`); unrelated to these edits |

## Verdict by change

| Change | Inside approved requirements and decisions? |
|---|---|
| Spec 02 section 5: `dead_letters` columns, `ingest_skips`, `last_expiry_pass`, the "Ingestion records" table; STO-151 visible set; STO-162 detail; STO-167 | Yes. Storage for ING-046, ING-093 and ING-274, which spec 03 already requires; additive (STO-252) |
| STO-093, STO-103, STO-115, TIR-025, TIR-063, TIR-125, 5.3 step 1: the re-embed list written in the committing transaction; the dense-off orphan | Yes. Spec 04 open point 13 gave both questions to M1 P2 planning ("which settles both") |
| STO-160 `enqueue_in`, `append_in`, `deferred` start | Yes in substance. The rewording weakens the consent rule (M2) |
| TIR-061: a job that carries a re-embed list is `free` | **No.** A change in substance that contradicts master 6.3, D-010 and D-092, and weakens D-050 (M1). Open point 13 did not cover cost class |
| SEC-090 Windows variables; SEC-093 home variables and `config --get` | Yes. They reconcile ING-015 with SEC-093 and SEC-090 with what Python on Windows needs. SEC-093 still leaves known execution paths open (M4) |
| Spec 12 `ingest.ocr.min_chars_per_page` in M1; spec 13 OPS-103 | Yes |
| Spec 16 `parts` rows for DAT-032, the ING rows and SEC-043 | Yes. Correct in form and they match spec 03 section 21 and phase map 5.2. The `STO 160-168` row was missed (M3) |

The new job-queue forms fit the fencing, epoch and busy rules. `enqueue_in` and `append_in` run
inside the caller's transaction, which for the holder is already fenced (STO-197). `jobs` is not
a visible table, so neither form raises the epoch (STO-151). A busy failure rolls the job back
with the document, so the job and the change commit together or not at all, and STO-347 counts
nothing new. `append_in`'s `WHERE state = 'queued'` cannot race a claim or a control: each runs
in its own `BEGIN IMMEDIATE` transaction, and a queued job never holds a pending control
(STO-164 applies it at once). S1 and S2 cover two gaps in how the forms are stated.

## Must fix

### M1. TIR-061: a re-embed job declared `free` whatever its estimate (TIR-061, TIR-063, open point 15)

Text: "A job that carries a re-embed list is `free`: it is written inside the committing
transaction (TIR-063), and its size is bounded by the cap there (open point 15)."

What is wrong:

- Master 6.3 defines `cpu-heavy` as "expected to run longer than 5 minutes `[CAL]` or to use
  most of the machine", and the class decides consent (D-010). Under D-092, a `cpu-heavy`
  estimate above 30 minutes asks first. TIR-007 starts every `cpu-heavy` job of TIR-028 only
  through `request_consent`.
- Open point 15 admits that a full job runs 5 to 10 minutes with a small transformer. The same
  line of research 03, section 1.3 gives 0.3 to 0.7 passages per second for 149M to 600M models.
  D-033 lets the adaptive pick choose such a model for a small corpus, and lets the user choose
  a heavier one. At those rates a 5,000-id job runs about 2 to 4.6 hours as `free`: no consent,
  no notice and no `cpu-heavy` slot. That is the "surprise build of hours" that D-010 and D-092
  rule out, and the shared 4-core baseline that D-050 protects.
- An `append_in` grows the job after its enqueue. TIR-028 requires "an estimate before it
  runs", and TIR-063 gives the in-transaction job no estimate at all, so the estimate is missing
  or stale.
- Neither option in open point 15 holds the line for the mid-size case. A fixed cap of about
  2,400 ids is still 1 to 2 hours at 0.3 to 0.7 per second.

Fix: choose one and state it in TIR-061 and TIR-063, or take it to the owner if neither fits:

1. (Recommended) The in-transaction job is classified like any `embed` job. Its estimate is the
   number of listed ids times the space's seconds per chunk, from the stored MOD-064 timing. That
   is a read, not a model call, so it is allowed in the transaction. When no timing exists, the
   job is `free`. `append_in` refuses an append that would take the estimate past the 5-minute
   line, so every job stays `free` honestly and one run writes several jobs. The run's total
   re-embed estimate then goes through TIR-007 at the end of the run (ING-251): when the total
   passes the line, the run's re-embed jobs are set `paused` with `pause_reason = 'consent'`
   until the consent returns. The list stays durable and the class stays honest.
2. Write the job `paused` with `pause_reason = 'consent'` whenever its estimate passes the line,
   and request consent after the commit.

Either way, open point 15 shrinks to calibrating the cap. Its text should also name the
mid-size rates and D-033's heavier choice.

### M2. STO-160: the consent pause became optional

Old text: "A job whose cost class needs consent is enqueued `paused` with `pause_reason =
'consent'` and runs only after `resume`."
New text: "Each enqueue form may start a job `paused`: with `pause_reason = 'consent'` for a job
whose cost class needs consent, or with `pause_reason = 'deferred'` for a job its caller starts
deferred (ING-290, OPS-015)".

What is wrong: the rule was a must and is now a "may". Enqueuing a consent-needing job as
`queued` would satisfy the new text. The new test checks only that each form *can* start a job
paused, so it would pass with the consent rule broken (D-112 (7)). Nothing says which reason
wins when both apply.

Fix: "Every enqueue form (`enqueue`, `enqueue_in`) starts a job whose cost class needs consent
`paused` with `pause_reason = 'consent'`; it runs only after `resume`. A caller may also start
any job `paused` with `pause_reason = 'deferred'` (ING-290, OPS-015). When both apply the reason
is `consent`." Add a test clause: a consent-needing job enqueued through either form is `paused`
with `consent`, even when the caller asked for `deferred`.

### M3. Spec 16 row `STO 160-168` and section 11.2 miss the new M1 parts (RDM-003, RDM-201)

Spec 02 section 21 now reads: "These M0 requirements also have an M1 part ... STO-160
(`enqueue_in`, `append_in` and the `deferred` start); STO-162 (the unit detail); ... STO-167 (the
hash and processing fingerprint of a `document` failure)". Spec 16 still reads `| STO | 160 | 168
| M0 | jobs (parts: STO-166's count of STO-341's open failures is M1) |`, and section 11.2 lists
none of STO-160, STO-162 or STO-167. RDM-003 says "every requirement delivered in parts is listed
in section 11.2". The spec 02/04 writer listed this edit as a companion edit, and CH-047 did not
make it.

Fix: change the row's `What` to "jobs (parts: STO-160's `enqueue_in`, `append_in` and `deferred`
start, STO-162's unit detail, STO-166's count of STO-341's open failures and STO-167's hash and
processing fingerprint are M1)". Add STO-160, STO-162 and STO-167 to section 11.2. The same row
and list also leave out the M1 parts that spec 02 section 21 already gave STO-164 (controls at
the open-failure and busy requeues), STO-055 and STO-191 (the busy hold) and STO-288
(`STO_DB_READONLY`). These pre-date CH-045, so fixing them now is should-fix, but do it in the
same edit.

### M4. SEC-093: known code-execution paths remain for the read-only commands

The question was whether a global configuration, now readable through `HOME` and
`XDG_CONFIG_HOME`, can re-enable `core.fsmonitor`, hooks, a credential helper, `core.sshCommand`,
or an external diff or pager.

- `core.fsmonitor`, `core.hooksPath` and the pager: no. Command-line `-c` wins over the system,
  global and repository files, and `--no-pager` wins over `core.pager` and `pager.<cmd>`. The
  sentence "The `-c` overrides win over anything the system, global or repository configuration
  sets" is correct.
- The repository's own configuration was always read and is the hostile one, so passing the home
  variables adds no attacker-controlled input. ING-081 still allows these paths, through
  repository or global configuration:
  - `git log` runs `gpg.program` when `log.showSignature = true`.
  - `git log -p` and `--stat` run `diff.<driver>.textconv` by default. An external diff runs only
    with `--ext-diff`.
  - `git status` runs `filter.<driver>.clean` and `process` while it refreshes racily-clean
    entries.
  - In a partial or treeless clone, `status` and `log` lazily fetch missing objects. That starts
    the transport, and with it `core.sshCommand` and `credential.helper`.
  - `ls-files` (the only M1 call, ING-015) triggers none of these.
  - SEC-093 states "Every `git` call of ING-081", but neither its flags nor its test cover these
    paths.

Fix: add to SEC-093's fixed arguments `-c log.showSignature=false`, `-c protocol.allow=never` and
the environment variable `GIT_NO_LAZY_FETCH=1` (git 2.45 and later; `protocol.allow=never`
covers older versions). Add `--no-ext-diff --no-textconv` to every `log` call. For `status`'s
clean and process filters, which cannot be switched off by a wildcard `-c`, do one of two things:
(a) refuse `status` until M7 and add an open point owned by M7 planning (git roots) with an exit
test, or (b) state that `status` runs only with `--untracked-files=no
--ignore-submodules=all` and that filters remain a known limit, in an open point. Extend the test
so the repository and the global configuration also set `log.showSignature` with a
`gpg.program` script, a `textconv` driver, and a promisor remote whose `core.sshCommand` is a
script. No marker file may appear.

## Should fix

### S1. `append_in` is not classed as a holder write (STO-160, STO-053, STO-197)

STO-053 lets any process make "job enqueue and control (STO-160, STO-164)". `append_in` changes
a queued job's `parameters`, which is neither. STO-160 says only "in the same kind of
transaction". Fix: add to STO-160 that "`append_in` runs only inside a fenced transaction of the
lease holder (STO-197); it is not one of the writes STO-053 allows any process." STO-197 covers
it as a content write of the holder only if the text says so.

### S2. How a run knows "the job it wrote earlier" (TIR-063, ING-251 (1))

TIR-063 appends to "the `embed` job for that space that the same job ... wrote earlier". No text
says where that job id is held. Held in memory, it is lost on resume, and a new job is then
inserted (harmless). Fix: state it, for example "the run keeps, per space, the id of the last
job it wrote; after a resume it starts a new one". Or name a parameter such as `origin_job_id`,
so the test of the second document is deterministic.

### S3. TIR-026 still names `embed` for a re-embed listing

"it always names `embed` when `index.dense` is on and a chunk wants a vector or is listed in
`reembed`", and 2.5 still describes "the job names to enqueue after commit". The re-embed list
is now written in the transaction, so a delta that only re-embeds makes a caller enqueue a
backfill `embed` after the commit or at the end of the run (ING-251 (2)), with nothing for it to
do. Fix: name `embed` only for chunks that want a vector, or say that a delta whose only reason
is `reembed` is satisfied by the job written in the transaction. Adjust TIR-063's test clause
("puts it in `reembed` with `embed` named") to match.

### S4. The 5,000-id cap has no home (TIR-063, ING-251)

`5,000 [CAL]` names no key and does not say it is a code constant. Fix: name a key (for example
`tiers.t1.reembed_max_ids` in spec 12, so a test can lower it), or say it is a fixed constant
that P3 calibrates (open point 15).

### S5. `ingest_skips.rules_fingerprint` cites the wrong thing (section 5)

"`rules_fingerprint` (the fingerprint of the secret rule set that found the secret, ING-093's
rule-set version)". ING-093 records the "secret rule-set fingerprint (SEC-064)", which covers
more than the version (allow-list, disabled and extra rules). Fix: "...that found the secret,
SEC-064".

### S6. STO-160 return values and id type

`enqueue_in` does not say it returns `job_id`, and the element type of `append_in`'s `ids` is
not stated. TIR-063 makes them `chunk_seq` integers, but the plan's interface reads `ids:
Sequence[str]`. Fix: "`enqueue_in` returns the new `job_id`"; "`ids` are JSON scalars compared
by value (for `reembed_chunk_ids`, integers)". Also fix the plan's `append_in` signature.

### S7. SEC-093's `config` refusal criterion

"Of `git config`, only `config --get` runs ... any other `config` form is refused before a
process starts" does not say how a form is recognised. Fix: "a `config` call runs only when its
arguments are `--get` plus at most `--null`, `--type=<t>` or `--path`, and one name; anything
else is refused." Test with `config user.name x`, `config --get --edit` and `config --unset`.

### S8. Open point 15's facts (spec 04)

The point is well placed: TIR-061 and TIR-063 are spec 04's, and P3 owns the embed job and the
timing. Its facts are incomplete, though. It omits the 0.3 to 0.7 passages per second of mid-size
models (research 03, section 1.3) and D-033's heavier choice, and its first option cannot hold
the line for them. After M1 is fixed, keep only the calibration question and state these rates.

### S9. Amending `0002_m1.sql` in place after D-111 (section 5, "Schema")

"It is amended in place, which STO-251 allows until the first public release" is consistent with
STO-251's wording. But STO-251's reason, "no database outside tests exists", stopped being
strictly true when the repository went public (D-111). A database someone built from the public
`main` will refuse with `STO_MIGRATION_FAILED` after the amendment. Fix: add one sentence
accepting this for a pre-release work-in-progress repository. Or use a new `0003` script, which
costs nothing.

### S10. Phase map section 5.1 places M0 IDs as "(P1)"

The rows `STO-160 (P1)`, `STO-162 (P1)` and `STO-167 (P1)` sit under "Clauses tested in a later
phase than their ID". These are M0 requirements with an M1 part (spec 02 section 21), and the
phase map lists those in section 5's table. Fix: move the three rows to the section 5 table with
phase P2.

### S11. `docs/changes.md` has no rows CH-044 to CH-049

The spec headers cite CH-045, CH-047 and CH-049, which do not exist yet. Fix: add the rows
before the commit. The writers' reports propose the text.

### S12. Cross-file references not repointed

- `docs/prompts/kickoff-m1-tier1-end-to-end.md` line 124 still cites "Spec 04 open point 13"
  (living document). Repoint it to TIR-063 and TIR-025.
- Spec 04's section 15 interface table does not list its new need of spec 02 (STO-160
  `enqueue_in`, `append_in`).
- Spec 03 section 22's row for spec 02 does not list the `dead_letters` columns, `ingest_skips`
  or `last_expiry_pass`, which spec 02's needs table now attributes to spec 03 (spec 03 is the
  other reviewer's file).

### S13. Readability: TIR-063

TIR-063 is now one table cell of about 500 words holding trigger, coalescing, parameters, the
no-space case, selection, the refusal exception, the dense-off case and five tests. Fix: move
the coalescing rule and the parameters into a short "Re-embed job" table under 5.3, and keep
TIR-063 to the trigger, the durability rule and the tests.

## Checked and found sound

- The SEC-090 Windows list holds no secret-bearing name. The KEY, TOKEN, SECRET, PASSWORD and
  CREDENTIAL rule wins, and names compare without case on Windows. `SYSTEMROOT` is needed for
  sockets and side-by-side assemblies, and the others are read by the standard library as
  stated.
- SEC-093 passes the home variables to `git` only, not to parser children. No `GIT_*` variable
  passes from the server, so `GIT_CONFIG_GLOBAL` and `GIT_DIR` cannot redirect git.
- Spec 16's `parts` rows use the existing form ("`What` (parts: ...)"). The IDs match spec 03
  section 21 exactly (ING-011, 016, 032, 043, 045, 061, 153, 181, 242, 292, 311, 334) and phase
  map 5.2. SEC-043 agrees across spec 15 section 22, spec 16 and 5.2. Spec 01 has no milestone
  section, so DAT-032 needs no matching sentence there.
- Spec 12: `ingest.ocr.min_chars_per_page` in M1 matches ING-115 and CFG-060. The M7 row
  excludes it.
- OPS-103 matches spec 02's "Ingestion records" table, and OPS-134 and the snapshot table of spec
  13 section 10 empty the same tables.
- The re-embed parameter name `fingerprint` agrees across TIR-062, TIR-063 and ING-251.
- Unmarked numbers: none new. Open point 15's arithmetic (5,000 ids at 8 to 18 per second is
  about 4.6 to 10.4 minutes; 2,400 at 8 is 5 minutes) is right.
- The open-point numbering is kept. Spec 04 marks 13 as used, and spec 02's "1 to 22 have been
  used" covers 19. No remaining citation of either removed point exists in `docs/specs`, `src`
  or `tests`.
- The code comments now cite TIR-063 and still describe the code as it is (enqueue after commit)
  until Task 27 rewrites them, which the plan lists.

Not ready: 4 must-fix findings
