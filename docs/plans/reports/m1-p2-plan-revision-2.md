# M1 P2 plan revision 2: the re-review, durable re-embed marks, CH-054 and CH-055

Plan edited in place: `docs/plans/2026-12-10-m1-p2-ingestion.md` (uncommitted; status still
"Draft, in plan review"). No spec, change log, decision log, code or test was edited. Inputs:
the re-review `docs/plans/reviews/m1-p2-plan-rereview.md` (RR-01 to RR-14, RR-S01 to RR-S11),
the owner's decisions of 2026-12-11 (durable re-embed marks, CH-054; the `cpu-heavy` case of
kind `consent` in M1 at P3, CH-055), the specs as they stand (spec 02 section 5 and STO-051,
STO-061, STO-103, STO-107, STO-109, STO-140, STO-160 to STO-168, STO-282; spec 03 section 4,
ING-012, ING-017, ING-019, ING-060, ING-063, ING-093, ING-251, ING-290, ING-295, ING-352; spec
04 sections 2.4, 2.5, 5.3, TIR-007, TIR-025, TIR-026, TIR-028, TIR-061, TIR-063, TIR-125; spec
13 section 4, OPS-030 to OPS-035, OPS-088, OPS-089; spec 15 SEC-090, SEC-093, SEC-121,
SEC-301), the report `m1-p2-task-01-review-fixes-d.md`, and the P1 code named in item B.

## 1. Must-fix findings

| ID | What changed, or why it no longer applies |
|---|---|
| RR-01 | Partly moot (no held set, no set consent). What holds is built: choice 6 and the Interfaces add a `ConsentGate` protocol (`request(ConsentRequest) -> ConsentOutcome`: `approved`, `approved_told`, `pending` with `approval_id`, `refused`), called outside any transaction, and `IngestEstimator.embed_run(fingerprint, *, chunks) -> Estimate` (stored time per chunk or MOD-066's estimate with its `basis`). Both live in `ingest/services.py` (Task 29) with fakes in `tests/support/ingest_fakes.py`. P2 tests the class, write, re-check, notice and the `refused` and `pending` outcomes against fakes (Task 30); P3 binds `request_consent` (CH-055) and `estimate`, and the approval making the job `queued` (OPS-089) is P3's (Carry-forward rows) |
| RR-02 | (a) Moot for the held set; the end-of-run job's own consent fields remain a real gap: STO-160's enqueue forms carry no `consent_ref`, `approval_id` or `wait_for`. Not settled by the plan: open point 1, with options. (b) Fixed: `enqueue_in` takes `not_before` (Interfaces; Task 10's test; Task 30's expiry successor uses it) |
| RR-03 | Moot: there is no `held` pause reason. `reembed_marks` goes into `0002_m1.sql` (Task 10), additive; `0001_base.sql` is not touched |
| RR-04 | Moot for `held`, `append_in`, `release_in` and STO-197's P2 row (removed by CH-054). The carry-forward row now names STO-160 (`enqueue_in`, `needs_consent`, `deferred`), STO-162 (detail, `unit_details`, deletion in `finish`'s transaction), STO-167 (null included) and STO-168 (report read before `finish`), each with a Task 10 test |
| RR-05 | Fixed. Task 27 changes `tiers/indexing.py` (`mark_reembed`, the dense-off orphan, no `embed` for a `reembed`-only delta) and the P1 assertion in `tests/tiers/test_indexing.py` near line 953, red first on P1's code; the stale docstrings in `tiers/indexing.py` 91 to 93, `ingest/commit.py` 73 to 75 and `ingest/propagate.py` 890 to 892 are rewritten. Choice 1 and Task 29 state that per-document `delta.jobs` are used only for eager jobs; Task 29's `test_no_embed_job_per_document__ING_251` and Task 30's `test_end_of_run_writes_one_embed_job_per_space__ING_251__TIR_063` test one job per space at the end and none per document |
| RR-06 | Moot (no held jobs, no total over a set, no release). The surviving clauses are tested in Task 30: no job while an `embed` job of the space is `queued`, `running`, `paused` with `consent` or with `deferred`; the estimate's count is wanting plus `count_marked`, with a timing that puts the class across the line only when the marks are counted; the check and the write in one fenced transaction (`find_active_in` then `enqueue_in`) |
| RR-07 | Fixed (choice 17, Interfaces, Tasks 26 and 27). `prepare_document` calls `store_original` (`OriginalsStore.put` from the temporary copy, then deletes the copy) after the scan passes and outside any transaction; `commit_document` calls `OriginalsStore.record` inside the write. Allowed by STO-061 (files outside the database are written before the transaction that references them; a crash leaves at worst an unreferenced file, which collection removes), STO-140 (the row is written in the document transaction after the object exists) and ING-060 (the copy goes to its content-addressed name after the scan, before the version becomes `current`). A failure after the `put` leaves an unreferenced object for `collect_unreferenced` (STO-282): Task 27's `test_failure_after_put_leaves_only_an_unreferenced_object__ING_003`; `test_prepare_opens_no_transaction__ING_003` now covers the `put` |
| RR-08 | Fixed: Task 12 follows ING-019 as written (the root directory with its name's case swapped, failing that its first lettered entry; with none, the system default recorded as assumed, `probed = 0`), testing both branches on every system. The mount-point concern the old text raised is dropped; if the coordinator wants it kept, it is a spec question for ING-019, not a plan one |
| RR-09 | Fixed: Task 8's SEC-093 tests follow the spec's M1 test list: repository and global configuration under a temporary `HOME`, scripts for `core.fsmonitor`, a hook, `gpg.program` with `log.showSignature = true`, a `textconv` driver, a promisor remote's `core.sshCommand`, with `protocol.ssh.allow=always`; the M1 calls run with every fixed argument and `GIT_NO_LAZY_FETCH=1`; no marker. A new `build_git_call` lets `test_each_fixed_argument_is_required__SEC_093` check every fixed argument (the per-protocol `never` flags of CH-054 included) with a planted removal of each; scripts no M1 command can trigger are recorded in the report with that test as their guard. The refused list matches SEC-093 (`config user.name x`, `config --get --edit`, `config --unset`, `log`, `status`, plus `rev-parse` and `describe`) |
| RR-10 | Fixed. `HF_HUB_DISABLE_TELEMETRY` is gone. `scrubbed_env()` always holds SEC-121's two flags (`HF_HUB_OFFLINE=1`, `TRANSFORMERS_OFFLINE=1`) and drops every other `HF_*` name (Task 8's test); the server setting them at start is SEC-121's, P3's. Task 13's no-socket test and the `tokenizers` row rest the parent's offline guarantee on `Tokenizer.from_file`, Task 5's import scan and the socket test |
| RR-11 | Fixed. Task 4's `test_rule_fingerprint_golden_vector__SEC_064` uses spec 03 section 4's inputs, bytes and hex (`92f1f9...8442`), the `reason` and `disabled`-order invariance, and each other key changing it. The new Task 37's `test_golden_vectors__ING_045__MST_126` checks both arrays' bytes and both hex values (`d48c21...cbaa`) and the whole-float case (`5445c6...768a`); `test_options_table_matches_spec__MST_126` checks keys, JSON types and "Applies to"; `test_options_present_at_default_and_only_for_their_formats__ING_045` covers the default-while-unregistered and per-format rules |
| RR-12 | Fixed by re-sequencing (section 3 below). (a) `storage/worker.py`: Task 10 in wave 2, Task 7 in wave 3. (b) The coordinator commits the `SUITE_TABLE` lines and `__init__.py` files before wave 1; the nested-quantifier check lives in `tests/support/regex_check.py` (Task 4, wave 1) and Task 6 (wave 2) imports it. (c) XML dropped from Task 20's test; Task 19 keeps it. (d) `ingest/fingerprint.py` is a new Task 37 in wave 5; Task 28 (wave 8) keeps the per-format assertion against the real encoder. (e) `CorpusHandle` moves to `ingest/formats.py` (Task 15). (f) ING-290 moves to Task 31 (new choice 18: a stat-only discovery gives the bytes to read; previous bytes per second or `first_run`); the seams are all Task 29's, so Tasks 30 and 31 share no dependency. (g) ING-001's map test moves to Task 30, reading a finished run's report spans and a paused job's `unit_detail` (ING-295 as CH-054 words it); Task 27 returns the spans in `DocumentOutcome`; the ING-093 "does not parse again" assertion moves to Task 28 (`test_skip_record_consulted_only_in_skip_mode__ING_093`) |
| RR-13 | Fixed: new section "Kill and resume tests" names, per test, the method, marker and suite, timing key and stop helper. Task 10's two tests run in process (the `tests/storage/test_jobs.py` pattern: `requeue_orphaned` with a higher `LeaseToken` generation; unmarked, `storage-core`, no timing key, no child). Child tests use `worker_entry --exit-after-unit`, `slow` and `process`, `LAPSE_S`, `procs.stop` in a `finally`. Task 16's parent-death test uses a new `PARSE_WATCHDOG_TEST_S` in `tests/support/timing.py` |
| RR-14 | Fixed: Task 33 has its own unit, U13, on Opus high, and Task 33's suggested model is Opus high; Task 13 (tokenizer) is U9 on Sonnet high |

## 2. Should-fix findings

| ID | What changed, or why not |
|---|---|
| RR-S01 | Header: decisions D-001 to D-116, D-092 and D-114 to D-116 named; spec list adds spec 02's Re-embed marks, spec 04 section 5.3 and spec 13 section 4. Task 1's summary rewritten to CH-044 to CH-055. The open-points sentence replaced by open points 1 and 2. **Not done (not my file):** the phase map's section 2 P2 row still says P2 needs "from P3, `pick_embedder` and `estimate`" (checked after the other agent's edits) |
| RR-S02 | Task 5 now owns `tools/supply_chain/licence_scan.py` and `supply-chain/README.md`; the override's version rule (SEC-301, CH-054) has a test at another version; the GCC-runtime check of the `pypdfium2` wheels goes to the owner if found (D-116); Owner points record Task 2's items 4 and 5; Task 5 adds the `tsx` and PHP grammar loads and `test_language_model_loads_without_pickle__ING_121` |
| RR-S03 | (a) Choice 3 and Task 29's ING-297 test count the commit raises apart from the record checkpoints'. (b) Settled by ING-295 as CH-054 words it: a stage run by an earlier process is omitted; choice 3, choice 12 and Task 30's ING-295 test say so. (c) Choice 15 and Task 29's new `test_failure_streak_fails_job_and_new_sync_goes_on__ING_352__ING_292` follow ING-352: a new `sync` is a new job, finds committed documents `unchanged`, skips the streak `previously_failed` |
| RR-S04 | ING-093's `tmp/` copy: Task 27. ING-017: Task 14 (silent, uncounted skip) and Task 31 (`test_path_inside_data_home_refused__ING_017`). ING-063 not counted against retries: Task 29. STO-167 null included: Task 10. DAT-031 refused kind and malformed or oversize values: Task 26 and the error-boundary rows. SEC-090 case-insensitive names on Windows: Task 8. ING-060 `private_dir` and `private_file`: Task 26. "No space, no job": Task 30 (and Task 36 for no mark). `options` keys at their defaults and per format: Task 37 |
| RR-S05 | Task 12's NFC test branches on what the directory lists, not on the platform |
| RR-S06 | Not settleable in the plan (a spec edit): open point 2, options and a recommendation. Task 12 follows file identity meanwhile |
| RR-S07 | Task 16 owns `tests/support/timing.py` (file structure and ownership) |
| RR-S08 | ING-310's test moves to Task 31, beside `sync_start`, and asserts the scan finds `sync_start` |
| RR-S09 | Task 10's consent test passes `needs_consent` from the caller (a `paid` job; a `cpu-heavy` job after `pending`), as STO-160 now states; choice 18 says an ingestion job asks no consent |
| RR-S10 | One name: `test_ingest_keys_match_spec_12_table__CFG_060` |
| RR-S11 | `rev-parse` and `describe` added to the refused list |

## 3. The new wave table

| Wave | Tasks | Depends on |
|---|---|---|
| 0 | Coordinator: `SUITE_TABLE` lines and `__init__.py` files | — |
| 1 | 4 secret scan, 5 dependencies, 8 hardening, 11 ignore | P1, I1, Tasks 1 to 3 |
| 2 | 6 injection, 9 keys and codes, 10 schema and queue, 15 block model | U1 for 6; U2 for 15 |
| C1 | | U1 to U6 |
| 3 | 7 redaction, 12 roots, 13 sizing tokenizer, 36 re-embed marks (new) | U1; U5; U2 |
| 4 | 14 discovery, 16 parse pool, 33 `secrets test`, 35 drafts | U3, U6, U8; U3, U6; U1, U4; U6, U9 |
| C2 | | U7 to U14 |
| 5 | 17 PDF, 18 Office, 25 metadata, 37 fingerprint (new) | U6; U3 for 18; U1, U4 for 37 |
| 6 | 19 HTML/EPUB/XML, 20 text formats, 22 code, 23 tables | U6; U3 for 19; U14 for 22, 23 |
| C3 | | U15 to U18 |
| 7 | 21 email/notebooks, 24 chunker, 26 acquisition, 32 listing | U17; U14, U18; U5, U11; U5, U8, U11 |
| 8 | 27 one document, 28 sync | U1, U4, U10, U12, U15, U16, U19 to U21; U5, U8, U11, U15, U21 |
| C4 | | U19 to U24 |
| 9 | 29 job core and seams | U23, U24 |
| 10 | 30 end of run, report, expiry; 31 operations | U25 |
| C5 | | U25 to U27 |
| 11 | 34 end to end | everything |
| C6 | | U28 |

Every wave has at most four tasks, no task depends on a task of its own or a later wave
(checked by hand against each task's interfaces), and the tasks of a wave share no file (file
ownership table). The review units are renumbered U1 to U28; each "Before" column names the
tasks that wait for it. Two new tasks: 36 (`VectorIndex` marks: `storage/embeddings.py`,
`storage/protocols.py`, the contract suite; Opus high) and 37 (`ingest/fingerprint.py`; Sonnet
high, reviewed with Task 25 as U15 on Opus high).

## 4. Owner decisions carried

- **B, durable marks (CH-054).** Choice 1 rewritten; no `held`, `append_in`, `release_in`,
  `reembed_chunk_ids`, cap or coalescing remains in the plan (grep). The document transaction
  writes marks through `index_changes` (Task 27) over Task 36's `mark_reembed`; Task 10 adds the
  table, `enqueue_in`, `needs_consent`, `deferred` and `find_active_in`; Task 30 writes one
  end-of-run job per space (none while one is `queued`, `running` or `paused`; none on a failed
  or cancelled run), classed from wanting plus marks, with consent through the seam and
  `TIR_EMBED_QUEUED` (Task 9 registers it in a new `tiers/codes.py`). Who tests what: P2 tests
  the marks written, kept and deleted by storage (Tasks 27, 36), the mark surviving a kill
  (Task 29) and the end-of-run job's class, write, re-check and notice against fakes (Task 30);
  the `embed` job that consumes marks (selects them, deletes each with its vector, `unmark`,
  re-embeds after a cancelled job) is **P4's**, not P3's as the brief said: the phase map gives
  "the embed job" to P4 (section 2 and P4's content) and TIR-061 and TIR-063 are P4 IDs
  (section 4). P3 binds the estimate and consent seams.
- **C, `cpu-heavy` consent in M1 at P3 (CH-055).** Owner points say so; P2 uses it only through
  `ConsentGate`. The other agent's spec 13, spec 16 and phase map 5.2 edits carry CH-055 (read
  at the end); nothing in the plan conflicts with them.
- **D, CH-054's other changes.** SEC-093's per-protocol flags and M1 argument check (choice 10,
  Task 8); SEC-301's override rule (Task 5); ING-295, STO-162 and STO-168 (choice 12, Tasks 10
  and 30); the `options` JSON types (choice 9, Task 37); `TIR_EMBED_QUEUED` (Tasks 9 and 30);
  ING-352's text (choice 15, Tasks 9 and 29).

## 5. Not settled (for the coordinator)

1. **Open point 1, the end-of-run job's consent fields.** STO-160 gives the enqueue forms no
   `consent_ref`, `approval_id` or `wait_for`, but a job approved by elicitation stores its
   `consent_ref` (OPS-032) and a `pending` one waits with `wait_for = cost` and its
   `approval_id` (spec 13 step 7, OPS-089), and spec 04 5.3 writes the job through
   `enqueue_in`. Options: (a) a STO-160 clarification letting both forms store the three
   columns (CH row and `spec-reviewer` pass before Task 10), recommended; (b) P3's binding sets
   them afterwards in a second transaction, leaving a window with no `approval_id`. Related and
   P3's: how the pending approval learns the job's id (OPS-089 ends the request `done` with the
   `job_id`).
2. **Open point 2, ING-012 against ING-017** (resolved paths or file identity): an ING-012 edit
   to file identity is recommended, before wave 3.
3. **Phase map rows the plan relies on, not yet there** (not my file; checked after the other
   agent's edits): a 5.1 row for ING-251 (P2), "the end-of-run `embed` job's estimate and
   consent request through the bound `estimate` and `request_consent`", tested in P3; P3's
   "From P2" line naming `request_consent` and `embed_run` beside `pick_embedder` and
   `estimate`; section 2's stale P2 row (RR-S01). The plan's carry-forward states these terms.
4. **Choice 18 (ING-290's start estimate)** is a new plan choice: a stat-only `discover`
   before the job is written. It is within ING-290 but makes the start operation walk the roots
   before it returns; a reviewer should check it against MST-035's "returns at once".
5. **Task 36's `orphan`** deletes marks for every orphaned id, the dense-off orphan of TIR-025
   included. Spec 02 lists unindexing as the orphan that deletes marks; for the dense-off case
   the deletion changes nothing observable (an orphaned chunk wants a vector, STO-105). Stated
   in Task 36; a reviewer may prefer a flag.
6. **Unreferenced object between `put` and commit.** `collect_unreferenced` must not run
   between them; with `data.worker.max_running_jobs = 1` it cannot. U23's focus names the order;
   STO-282 says it deletes only what a check has classed as unreferenced.

## 6. Checks

| Command | Exit | Result |
|---|---|---|
| `uv run pytest -q tests/docs -k RDM_203` | 0 | 7 passed |
| `uv run pytest -q --suite docs --suite config --suite pipeline` | 1 | 947 passed, 1 failed: `test_m0_order_of_work__RDM_210` (the plan is a draft), as expected |
| Script: every requirement-map row's test is defined in its own task's section and carries its ID; every test named in a task carries an ID | — | 181 rows, 0 problems |

## 7. CH-056 alignment

The specs changed under CH-056 (`docs/changes.md`; `docs/plans/reports/m1-p2-task-01-review-fixes-e.md`).
The plan now follows them. Section 5's items 1 and 2 are settled. Item 3's phase map rows now
exist.

| CH-056 change | Where the plan follows it |
|---|---|
| STO-160 consent fields (`job_id`, `consent_ref`, `wait_for`, `approval_id`, with `needs_consent`) | "Interfaces": both enqueue forms take them. Task 10 adds `test_consent_fields_stored_as_given__STO_160`: the values are stored as given, a new `job_id` is made by default, and `wait_for` or `approval_id` without `needs_consent` raises `ValueError` and writes no row. Open point 1 is removed. Also updated: file ownership, U5 and the carry-forward row |
| ING-012 by file identity | Task 12's overlap test uses `st_dev`, `st_ino`, and also covers a link. Open point 2 is removed |
| Spec 04 section 5.3, the write step | Choice 1 is rewritten in five steps: read, estimate, consent, write, present after all. The step runs only while dense is on. Presence means `queued`, or `paused` with no `cancel` pending, and a `running` job does not count. The `bound` is {`chunk_seq`, `artifact_seq_high`, `max_mark_seq()`}. Each id is counted once and the `job_id` is fixed before the consent request. `ConsentGate.request` is called outside any transaction, naming the `job_id`. One fenced transaction re-checks and writes through `enqueue_in` with the bound and the consent fields. When the re-check finds a job, the step writes none and calls `ConsentGate.job_gone` (new seam method). The step lives in the new `ingest/embed_write.py` (`write_embed_jobs`, `EmbedBound`, `WriteStepOutcome`), owned by Task 30, so the later triggers can call it. Task 30's tests are rewritten, and `test_present_after_all_writes_none_and_ends_the_request__ING_251` is new. Error-boundary rows were added for `job_gone` and for a stop between consent and write |
| `reembed_marks.mark_seq` AUTOINCREMENT, unique pair; `max_mark_seq`; marks in every space, `retired` included | Task 10's schema test (the `WITHOUT ROWID` it named is gone, since AUTOINCREMENT needs a rowid table). In Task 36, `marked` and `count_marked` take `max_mark_seq`, the new method is `max_mark_seq()`, and the mark has no `state` filter (a planted `retired` space row is marked). The read, page and `unmark` test follows spec 02's list. The carry-forward and derived values are updated |
| Marked count in `coverage`, `corpus_info`, `status` | `Coverage.marked` and `test_coverage_counts_marked__STO_105` (Task 36). Task 30's ING-253 report test carries the count. `corpus_info` (P3) and `status` with the `sync` hint (P5) are carry-forward rows |
| `OPS_APPROVAL_PENDING` for a job written pending | It is not in the catalogue yet (only `cli/output.py`'s exit mapping names it). Task 9 adds it to `model/codes_shared.py` and owns that file. The test is renamed `test_write_step_notices_registered__TIR_061`; it is not a map row |
| ING-031: an unchanged sync may write the job | Task 29's ING-031 test now states no wanting or marked chunk. Task 30 tests that an unchanged sync writes the job for work left behind |
| Restore and import write no job; the other triggers (dense turned on, empty selection, `prefix`) | Carry-forward rows, not P2 |
| SEC-093 adds `ftp`, `ftps` | Choice 10 and Task 8's per-argument test |
| Phase map section 2, P2 entry, P3 "From P2", 5.1 rows (ING-251 in P3, STO-105 in P2, STO-109 reads, STO-160 fields) | Owner points row, carry-forward rows and completion check 8 now cite them |

Requirement map: no map row's test name changed (181 rows; the map script finds 0 problems).
Open points: none. The next one is numbered 3.

**For the coordinator.**

1. The phase map's section 2 P2 row lists `mark_reembed` and the mark reads among what P2
   needs from P1. Section 5.1 gives their M1 clauses to P2, and the plan builds them in Task 36
   (wave 3). The plan follows 5.1. The section 2 wording may need a fix.
2. `ConsentGate.job_gone` is a seam method, not a direct call to P1's `storage.approvals.fail`.
   This lets P3's binding add the audit event that its approvals write. Task 30's test drives
   it through a fake that calls `fail`.
3. "A `cancel` pending" on a `queued` or `paused` job may not be reachable through P1's
   `control` rules (a cancel of a job that is not running takes effect at once). Task 10's test
   names the case, and the implementer's report says whether it can arise.

**Checks.**

| Command | Exit | Result |
|---|---|---|
| `uv run pytest -q tests/docs -k RDM_203` | 0 | 7 passed |
| `uv run pytest -q --suite docs --suite config --suite pipeline` | 1 | 947 passed, 1 failed: `test_m0_order_of_work__RDM_210` (the plan is a draft), as expected |

## 8. Final review, CH-057 and CH-058

Source: `docs/plans/reviews/m1-p2-plan-final-review.md` (FR-01 to FR-03, FR-S01 to FR-S17),
with the coordinator's decisions. Also aligned to CH-057
(`docs/plans/reports/m1-p2-task-01-review-fixes-f.md`) and CH-058
(`docs/plans/reports/m1-p2-task-01-review-fixes-g.md`).

### 8.1 Findings

| ID | Fix in the plan |
|---|---|
| FR-01 | Task 28 defines the rate. `RATE_KEYS` (`bytes_read`, `elapsed_s`, top-level keys of the run report) and `previous_rate(txn)` are in `ingest/sync.py`, and `dry_run_report` takes the rate. Test: `test_previous_rate_read_from_latest_succeeded_report__ING_032`, on planted rows. Task 30 writes the keys and Task 31 imports the reader. No same-wave or later-wave dependency remains |
| FR-02 | Task 27's tests are now `test_changed_chunk_marked_in_each_space__TIR_025__STO_093` and `test_dense_off_orphans_changed_vectors__TIR_025__STO_093`. STO-093 is added to Task 27's requirements, the carry-forward row, the carried clauses and completion check 8 |
| FR-03 | Choice 18 and Task 31 follow ING-290's consent clause (CH-058). The start fixes the `job_id` and calls `ConsentGate.request` outside any transaction (`user_call` or `system`, `one_off`). It then writes through `enqueue_in` with `consent_enqueue_args`. The new Task 31 test is `test_cpu_heavy_run_asks_before_its_job_is_written__ING_290`, which follows ING-290's test clause. The "asks no consent" sentence and the no-call assertion are gone. A new owner-points row says the coordinator decided this within D-092 |
| FR-S01 | Choice 18's walk has a time budget of 2 s `[CAL]`. Past it, the estimate is partial and says so: scaled by the ledger's file count on a later run, or a lower bound with a `cpu-heavy` class on a first run. Test: `test_start_walk_stops_at_its_budget__ING_290` (monkeypatched clock). An error-boundary row is added |
| FR-S02 | M1 has no `git_file` source, so `ingest.git.max_history_commits` is always absent. Task 37 tests only its absence for `folder` and `file` sources |
| FR-S03 | `secret_rules_array` moves to `security/secrets.py` (Task 4), and Task 37 imports it. Both use `model.ids.canonical_json`, so `ingest/fingerprint.py` has no encoder of its own. `options_for` converts values to the table's types before encoding. The planted faults are named |
| FR-S04 | `orphan` gains `drop_marks` (default true, for unindexing, P1's one caller). The dense-off orphan passes `False` and keeps the marks. Task 36's STO-103 test covers both cases, and Task 27's dense-off test checks that an earlier mark stays |
| FR-S05 | Task 10 gets the `JobQueue` region of `storage/protocols.py` and `job_queue_contract.py`. The File ownership row reads "`storage/protocols.py` \| 10 (W2), 36 (W3)". Tasks 29 and 30 use the protocol |
| FR-S06 | `test_write_step_is_fenced__ING_251` (Task 30): a stale lease writes no job, raises `LeaseLost`, and calls neither `job_gone` nor `after_write`. The planted fault is named |
| FR-S07 | `VectorIndex.count_wanting_or_marked` (Task 36) is one SQL count over a union that reads no `vector`. It honours the three limits and the `skip` pairs. Test: `test_wanting_or_marked_counted_once_within_bound__ING_251`, against a brute-force count |
| FR-S08 | `store_original` returns `PutResult \| None`. When `record` raises `FileNotFoundError`, the document is committed again `not_stored` with a warning (DAT-054); this is not a document failure and adds no step to the streak. Choice 17, an error-boundary row, U23, and the new Task 27 test `test_original_gone_before_record_commits_not_stored__DAT_054` |
| FR-S09 | Task 29's handler calls the picker after discover. The ING-006 map row and test move to Task 29 as `test_picker_called_after_discover_only_when_unassigned__ING_006` |
| FR-S10 | `worker_entry` registers `ingest_job_handler` with services from `ingest_fakes.py`, and the test plants a space. The error-class test is in process under P1's `_Runner`, marked `process`. The option is spelled `--exit-after-unit <unit>` everywhere |
| FR-S11 | `test_bundled_components_in_register_and_notice__SEC_301` (Task 5), with a planted removal |
| FR-S12 | The ING-003 map row now points at `test_document_commits_in_one_transaction__ING_003` |
| FR-S13 | Task 15 gives the ING-105 test its path, `tests/ingest/parsers/test_registry.py` |
| FR-S14 | With no gate, a `free` job is written and a `cpu-heavy` one is not. This is stated in Interfaces, the error boundary and Task 30's test |
| FR-S15 | The handler returns the report in its `JobOutcome`, and P1's runner passes it to `finish` |
| FR-S16 | Phase map. CH-058 fixed (a), (b) and (c). Nothing is left for the plan |
| FR-S17 | Task 30's ING-295 test counts one debug record per batch event, on the `retrellysrag.ingest.job` logger |

### 8.2 CH-057 and CH-058

| Change | Where |
|---|---|
| The bound gains `count`, read in one read transaction with the three limits. The job gains `skip`, empty at the end of a run | Choice 1 step (1), `EmbedBound`, `write_embed_jobs(..., skip=())`, Task 30's per-space test |
| `skip` entries are pairs: (id, `max_mark_seq()` at the refusal). An id is held out only while no newer mark exists | `count_wanting_or_marked`'s `skip: Collection[tuple[int, int]]`, Task 36's count test |
| `max_chunk_seq()` | `ChunkRepo.max_chunk_seq` in Task 36 (`storage/chunks.py`, now in Task 36's files and in File ownership). Test: `test_max_chunk_seq_is_highest_or_zero__ING_251` |
| Write step 6 | New seam method `ConsentGate.after_write(job_id, approval_id)`, bound in P3 over `settle_consent`. Choice 1 step (6). New test `test_request_decided_in_between_is_settled__ING_251`, plus an error-boundary row. A carry-forward row for `set_consent_wait` and `settle_consent` (P3) |
| Idempotence only while the first job is `queued` or `paused`; a repeat asks again beside the orphaned request | Choice 1 |
| ING-012: when `st_ino` is 0, the resolved paths decide | Task 12's overlap test |
| ING-290's consent clause; OPS-020 row; `job_gone` only when an approval misses | Choice 18, Task 31 and the interfaces (`consent`, `origin`). Step 5's `job_gone` call stays as spec 04 step 5 writes it |
| One new-job write | `consent_enqueue_args` in `ingest/services.py` (Task 29), used by Tasks 30 and 31. Test: `test_consent_answer_maps_to_enqueue_arguments__ING_251__ING_290` |

Requirement map: two rows changed (ING-003, ING-006). It still has 181 rows, and the map script
finds 0 problems.

### 8.3 Points that may need a spec edit

1. **`after_write` at the start of a run.** The plan calls it after ING-290's start writes a
   `pending` job, the same as write step 6. ING-290 and spec 13 section 4, step 7 (new job)
   do not name this step. Without it, a request denied before the job exists leaves the job
   `paused` until `resume` or `cancel`. Suggested fix: one sentence in ING-290, or in step 7,
   that refers to spec 04 5.3 step 6.
2. **New `VectorIndex` interface items.** Spec 02 section 18's `VectorIndex` list does not
   name `count_wanting_or_marked` or `orphan`'s `drop_marks`. Both are plan interfaces that
   serve spec text (write step 1; the deletion list). A line in section 18 would make them part
   of the protocol's contract.
3. **The partial walk on a first run.** A first run whose walk passes the budget is classed
   `cpu-heavy` with a lower-bound estimate. This is a `[CAL]` plan rule within ING-290's
   estimate. A spec sentence would make it binding for later phases.
4. **An unbound gate before P3.** With no gate bound, a `cpu-heavy` start is written `paused`
   with `deferred`. This applies only to P2's Python callers and lasts until P3 binds the
   gate. No spec edit is needed unless the coordinator wants it stated.

### 8.4 Checks

| Command | Exit | Result |
|---|---|---|
| `uv run pytest -q tests/docs -k RDM_203` | 0 | 7 passed |
| `uv run pytest -q --suite docs --suite config --suite pipeline` | 1 | 947 passed, 1 failed: `test_m0_order_of_work__RDM_210` (the plan is a draft), as expected |
| Map script (each row's test defined in its task, carrying its ID) | — | 181 rows, 0 problems |
