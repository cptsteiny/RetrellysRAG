# Plan final review: M1 phase P2, Ingestion

Plan: `docs/plans/2026-12-10-m1-p2-ingestion.md` (untracked draft, 2,377 lines, status "Draft, in
plan review"). Earlier reviews: `m1-p2-plan-review.md` (PR-01 to PR-42) and
`m1-p2-plan-rereview.md` (RR-01 to RR-14, RR-S01 to RR-S11), with the dispositions in
`docs/plans/reports/m1-p2-plan-revision-2.md`. Specs read as committed through `70ce576`
(CH-044 to CH-056, D-114 to D-116). During this review another agent began uncommitted edits to
specs 02, 03, 04, 13, 16 and the phase map (CH-057, no change-log row yet). Those edits are
not reviewed here. Section 5 lists the plan text they will touch. Line numbers refer to the
plan unless another file is named.

Commands run (read-only):

| Command | Result |
|---|---|
| `uv run pytest -q tests/docs -k RDM_203` | 7 passed, **exit code 0** |
| `uv run pytest -q --suite docs --suite config --suite pipeline` | 947 passed, 1 failed, **exit code 1**. The one failure is `test_m0_order_of_work__RDM_210` ("the plan is not approved ('\| Status \| Draft, in plan review \|')"), as expected for a draft |
| `uv run python tools/trace_check.py --milestone M1 --phase P2 --phase-map docs/plans/2026-11-29-m1-phases.md --report-only` | 177 untested, exit 0. The requirement map holds those 177 plus DAT-101, DAT-104, ING-122 and ING-142: 181 rows, no duplicate, no ID outside the phase |
| `uv run python tools/trace_check.py --milestone M1 --report-only` | 903 untested across M1, exit 0 |
| `uv run python tools/spec_check.py` | 0 problems, exit 0 |
| Script: for each map row, the test is defined in its own task's section, carries the row's ID and its file is named there; every test named in a task carries an ID | 0 problems. One name appears in two tasks, `test_xml_blocks_per_root_child_with_line__DAT_126`, and Task 20 only refers to Task 19's test |

Code read: `storage/protocols.py` (`OriginalsStore`, `JobQueue`, `VectorIndex`),
`storage/originals.py` (`record`, `collect_unreferenced`), `storage/jobs.py` (`finish`),
`storage/worker.py` (`JobHandler`, `_apply`), `storage/embeddings.py` (`orphan`, `wanting`),
`tiers/indexing.py` (steps 5 to 8, `EAGER_JOBS`), `tests/tiers/test_indexing.py` (lines 925 to
965), `tests/conftest.py` (`SUITE_TABLE`), `model/ids.py` (`canonical_json`).

## 1. The re-review's must-fix findings

| ID | Closed in the plan text? |
|---|---|
| RR-01 | Closed. The held-set consent no longer exists. `ConsentGate` (`request`, `job_gone`) and `IngestEstimator.embed_run` are Task 29's seams, faked in P2. P3 binds them (Carry-forward; phase map 5.1's ING-251 row and P3's "From P2") |
| RR-02 | Closed. Both enqueue forms take `not_before`, `job_id`, `consent_ref`, `wait_for` and `approval_id` (STO-160, CH-056). Task 10 has `test_consent_fields_stored_as_given__STO_160` |
| RR-03 | Closed: no `held` reason remains. `reembed_marks` is additive in `0002_m1.sql` |
| RR-04 | Closed. The carry-forward row names STO-160, STO-162, STO-167 and STO-168, each with a Task 10 test. STO-197's P2 row is gone from phase map section 5 |
| RR-05 | Closed. Task 27 changes `tiers/indexing.py` and the P1 assertion at `tests/tiers/test_indexing.py:952`, red first. Task 29 tests that no `embed` job is written per document |
| RR-06 | Closed. The marks are counted with the wanting chunks, by a timing that crosses the class line only with them. The re-check and the write are one fenced transaction |
| RR-07 | Closed. The `put` runs before the write and `record` runs inside it. FR-S08 covers the residual handling of `record`'s `FileNotFoundError` |
| RR-08 | Closed: Task 12 follows ING-019 |
| RR-09 | Closed: Task 8 follows SEC-093's M1 test list and tests each fixed argument |
| RR-10 | Closed: SEC-121's two flags only; the parent's offline guarantee is stated |
| RR-11 | Closed: Task 4 and Task 37 assert spec 03's golden vectors. FR-S03 is about the module that owns the encoder |
| RR-12 | (a) to (g) closed. A new dependency on a later wave is FR-01 |
| RR-13 | Closed: the "Kill and resume tests" table |
| RR-14 | Closed: U13 is Opus high |

## 2. Must-fix

| ID | Severity | Plan section | What is wrong | Spec or decision text | Suggested change |
|---|---|---|---|---|---|
| FR-01 | must-fix | Interfaces `dry_run_report(plan, previous: RunReport \| None)` (l.499); "Every other type ..." (l.560: `RunReport` "in `ingest/report.py` (30, with a minimal `RunReport` from 29)"); Task 28 `test_dry_run_writes_nothing__ING_032` ("with a previous run report a time estimate is added"); Task 31 `test_cost_class_and_deferred_start__ING_290` ("a second run uses the previous report's bytes per second"); waves 8 and 10 | **Wave order.** Task 28 (wave 8) takes and reads a `RunReport`, a type that Task 29 (wave 9) creates and Task 30 (wave 10) completes. Task 31 (wave 10) reads the bytes per second of a report that Task 30, in the same wave, builds. No task defines where the bytes read and the duration sit in the stored report, or how bytes per second is derived. Task 28's implementer must invent the shape, and Tasks 30 and 31 may then disagree with it | `start-milestone` 3.4: "tasks in a wave ... depend only on earlier waves"; ING-032: "with a previous run report it adds a time estimate from that run's bytes per second"; ING-290: "The estimate uses the previous run's bytes per second (ING-032)" | Define the reader in Task 28. One option is `previous_rate(txn) -> float \| None` in `ingest/sync.py`, together with the report keys it reads (for example `bytes_read` and `duration_s` under ING-294's per-step figures). Name the keys in Interfaces. Task 30's report writes them, and Task 31 imports the reader. Each test plants a `run_reports` row with those keys, so neither depends on a same-wave or later task. Another option is to move `RunReport` (its fields only) into a task of wave 7 or earlier |
| FR-02 | must-fix | Carry-forward rows "TIR-025's mark" (l.730); "Carried clauses" (l.2342 to 2346); Completion check 8; Task 27 tests | Phase map 5.1 gives this clause to P2 under **two** IDs: "TIR-025, STO-093 (P1) \| A changed chunk marked for re-embedding in each space of the corpus, in the caller's transaction, through `mark_reembed` ... \| P2". STO-093 also states that with dense off the call "marks nothing and orphans the chunk's vectors instead". No P2 test carries `STO_093`. The carried-clauses list names TIR-025 only, so completion check 8 ("each 5.1 clause given to P2 ... has its named test") cannot pass | Phase map 5.1: "The later phase's plan maps a test carrying the ID for each one, and its completion check lists them"; STO-093: "The same call marks the chunk for re-embedding in each space ... When `index.dense` is off the call marks nothing and orphans the chunk's vectors instead" | Rename Task 27's `test_changed_chunk_marked_in_each_space__TIR_025` to `..._TIR_025__STO_093`, or have `test_dense_off_orphans_changed_vectors__TIR_025` also carry `STO_093`. Add STO-093 to the carry-forward row, the carried-clauses paragraph and completion check 8 |
| FR-03 | must-fix | Choice 18 ("An ingestion job is not a job of TIR-028 and asks no consent"); Task 31 `test_cost_class_and_deferred_start__ING_290` ("no consent is requested for an ingestion job (a fake `ConsentGate` records no call)") | **The plan sets a test of behaviour that a binding decision forbids.** Under D-092 and master 6.3, any `cpu-heavy` job whose estimate exceeds `budgets.consent.cpu_heavy_ask_minutes` (30 min) asks explicit consent and shows the time. Spec 13 section 4 routes every `cpu-heavy` operation through `request_consent`, and its step 1 cites ING-290 for the told-and-may-defer case. Task 31's test would assert that a 3-hour first ingestion starts with no question. ING-290 and OPS-020 (which has no ingestion row) leave the over-30-minute case unstated. The plan cannot settle that by itself | D-092: "a `cpu-heavy` job ... whose estimate is longer asks first, like a costly operation, and shows time, not money"; master 6.3, `cpu-heavy`: "With a longer estimate: explicit, with a time estimate (D-092)"; spec 13 section 4: "Every `paid`, `delegated` and `cpu-heavy` operation ... goes through one function, `request_consent`" | Remove the "asks no consent" sentence and the test's no-call assertion. Two ways forward. (a) Recommended, within D-092: the start operations call `ConsentGate.request` for a `cpu-heavy` start (`approved_told` when the estimate is at most the ask minutes, otherwise `pending`, which starts the job `paused` with `consent`), tested against the fake, with P3 binding the gate. This needs a spec clarification of ING-290 and an OPS-020 row giving the origin and mode (for example `user_call`, `one_off`), with a CH row and a `spec-reviewer` pass. (b) If ingestion is meant to be exempt, the owner must decide, because that narrows D-092. Until then Task 31 tests only that the class is set and the estimate is stated |

## 3. Should-fix

| ID | Severity | Plan section | What is wrong | Spec or decision text | Suggested change |
|---|---|---|---|---|---|
| FR-S01 | should-fix | Choice 18; Task 31 | The start operation walks every named root (a stat-only `discover`) before it returns. On a large corpus that can take longer than "a few seconds" (ING-035 allows 10 s just to classify 10,000 unchanged files), which goes against MST-035. The reviser raised this point and the plan does not answer it | MST-035: "No operation that can exceed a few seconds blocks a tool call. It returns a job ID at once"; ING-290 | Give the walk a time budget, as `staleness_check` has. Past the budget, extrapolate from the files seen, or use the previous rate and the ledger's total bytes, and say in the result that the estimate is partial. Test the budget with a monkeypatched clock |
| FR-S02 | should-fix | Task 37 Interfaces `options_for(format_id, capabilities, settings)`, `processing_fingerprint(parser, format_id, settings, ...)`; test `test_options_present_at_default_and_only_for_their_formats__ING_045` ("`ingest.git.max_history_commits` only for `git_file` sources") | "Applies to: versions of `git_file` sources" depends on the source kind, which neither signature takes. So the test's positive case cannot be written against the interface | Spec 03 section 4, `options` table, "Applies to ... or the versions of `git_file` sources" | Add `source_kind` to both functions, or state that M1 has no `git_file` source (git roots are M7), so the key is always absent in M1, and test only its absence for `folder` and `file` sources |
| FR-S03 | should-fix | Interfaces: `ingest/fingerprint.py` holds `canonical_json(value) -> bytes` and `secret_rules_array(rules)`, commented "RuleSet.fingerprint hashes canonical_json of it"; Task 4 ("Task 37 reuses its array and encoder rule") | The two texts contradict each other. As written in Interfaces, `security/secrets.py` (Task 4, wave 1) would import from `ingest/fingerprint.py` (Task 37, wave 5). That reverses the stated layering and depends on a later wave. `canonical_json` also already exists in `model/ids.py` (D-101, returning `str`). The `.0` rule for float keys cannot sit in a generic encoder, because only the `options` table knows which keys are floats | Architecture: "`ingest` imports `storage`, `security`, `models` and `tiers`, never the reverse" | Put `secret_rules_array` in `security/secrets.py` (Task 4) and have Task 37 import it. Reuse `model.ids.canonical_json`. State that `processing_array` converts each `options` value to its table type before encoding |
| FR-S04 | should-fix | Task 36 Interfaces ("`orphan` deletes the marks of the ids it orphans in every space: ... for TIR-025's dense-off orphan it changes nothing observable") | Spec 02's deletion list has the orphaning of a chunk *that stops being indexed*, not the dense-off orphan. Deleting there is observable: `coverage.marked` and ING-253's marked count drop while dense is off. The plan also changes `orphan` for every caller | Spec 02 section 5, Re-embed marks, Deletion: "the orphaning of a chunk that stops being indexed, in every space (STO-103)"; STO-103 | Keep the marks on the dense-off orphan, for example with a `drop_marks` keyword that `index_changes` sets only for removed ids, and test both cases. Otherwise ask for a spec clarification first |
| FR-S05 | should-fix | Task 10 files; File ownership; Interfaces `SqliteJobQueue` | Task 10 changes `enqueue`, `checkpoint` and `record_failure` and adds `enqueue_in`, `find_present_in`, `unit_detail` and `unit_details`. These are methods of the `JobQueue` protocol in `storage/protocols.py`, which has a contract suite (`tests/storage/contracts/job_queue_contract.py`). Neither file is in Task 10's list. Task 30's interfaces name the concrete `SqliteJobQueue` | `.claude/rules/python.md`: storage is used through a `Protocol` (MST-040); "A protocol's contract suite covers every obligation the protocol states" | Give Task 10 the `JobQueue` region of `storage/protocols.py` and `job_queue_contract.py`, and add the row "`storage/protocols.py` \| 10 (W2), 36 (W3)" to File ownership. Tasks 29 and 30 use the protocol |
| FR-S06 | should-fix | Task 30 tests; error-boundary row "End-of-run `embed` job: the fenced write" | No test shows that the write step's transaction is fenced. A write under a stale generation should write no job and raise `LeaseLost`, and the step should then not call `job_gone`. Every planned test passes if `write_embed_jobs` uses an unfenced `store.write` | Spec 04 5.3 step 4: "One write transaction, fenced when the caller is the lease holder"; ING-251 (2): "in one fenced transaction"; STO-197 | Add `test_write_step_is_fenced__ING_251` to Task 30. Planted fault: the write opened without the lease |
| FR-S07 | should-fix | Choice 1 step (1); Task 30 Interfaces ("`VectorIndex`'s `wanting`, `marked`, `count_marked` and `max_mark_seq`") | No read gives "the distinct index ids within the bound that want a vector or are marked". P1's `wanting(txn, fingerprint, *, limit)` has no bound filter and returns a list, and `count_marked` cannot remove overlap with the wanting ids. An implementer will list every wanting and marked id into memory at each run end, up to a million ids at M1's scale | Spec 04 5.3 step 1; TIR-061 | Name the read. Either Task 36 adds `count_wanting_or_marked(txn, fingerprint, bound)` (one SQL count over a union, reading no `vector`) with a contract test, or Task 30 states the paged algorithm and its memory bound |
| FR-S08 | should-fix | Interfaces `store_original(originals, acquired) -> OriginalState`; choice 17 | `OriginalsStore.record(txn, put: PutResult, ...)` needs the `PutResult`, which `store_original` does not return. `record` also raises `FileNotFoundError` when the object has gone, which can happen when `collect_unreferenced` moves it aside under `data.worker.max_running_jobs` above 1. The plan does not say what that error means, so it falls into the per-document rule and counts towards ING-352's streak | STO-140; STO-061; DAT-054 | Return `PutResult \| None` (None means `not_stored`). State the class for `record`'s `FileNotFoundError`: put the object again once outside the transaction and retry the commit, or commit with `not_stored` and a warning (DAT-054). Add an error-boundary row and a test |
| FR-S09 | should-fix | Task 30 `test_picker_called_after_discover_before_embed_only_when_unassigned__ING_006`; File ownership (`ingest/job.py`: "30 adds the end-of-run step") | The picker is called after discover, which is in Task 29's region of `ingest/job.py`, but Task 29's handler description leaves it out. The ING-006 row is Task 30's, and Task 30 owns only the end of the run | ING-006: "picked ... once the first ingestion has sized the corpus, after the discover step" | Have Task 29 call `services.picker` after discover and move the ING-006 row and test to Task 29, or let Task 30 own that region and say so in File ownership |
| FR-S10 | should-fix | Task 29 `test_document_states_and_resume_at_each_state__ING_002__ING_291`, `test_worker_error_classes_mapped__ING_292`; Task 29 Interfaces (`worker_entry --exit-after-unit <prefix>`, table: `<unit>`) | (a) The child worker needs `IngestServices` (a parse runner, fakes for the picker and estimator, and an embedding space so that the mark exists). Nothing says how `worker_entry` builds them in the child. (b) The error-class test runs handlers through the worker's rules, but its method and marker (`process` in process, or a child) are not named. (c) The option is written as `<prefix>` in one place and `<unit>` in another | Global Constraints, Markers; `.claude/rules/testing.md`, "Lease kit" | State that `worker_entry` registers `ingest_job_handler` with services from `tests/support/ingest_fakes.py` (`InlineParseRunner`, a planted space), name the error-class test's method and marker, and use one spelling of the option |
| FR-S11 | should-fix | Task 5 tests; carry-forward row "SEC-301's clause for bundled runtime libraries" | No test checks the register and NOTICE entries that SEC-301 and D-115/D-116 require: `lxml` with libiconv, `regex` with its CNRI part, and each bundled component of `pypdfium2` and `Pillow`. The only P2 test of this carried clause is the override test. Phase map section 5 asks for a named test of each M1 part | SEC-301: "recorded in its register entry and in NOTICE"; D-116: "each register entry names the bundled components, NOTICE names each"; phase map section 5: "each phase plan names a test for the M1 part explicitly" | Add `test_bundled_components_in_register_and_notice__SEC_301` to Task 5, with the component lists read from Task 2's report section 10 and a planted removal that fails |
| FR-S12 | should-fix | Requirement map, ING-003 row | The row names `test_prepare_opens_no_transaction__ING_003`. That test would pass if steps 3 to 7 committed in two transactions, so it does not test the requirement's main clause. Task 27's `test_document_commits_in_one_transaction__ING_003` does | ING-003; D-112 | Point the row at `test_document_commits_in_one_transaction__ING_003` |
| FR-S13 | should-fix | Requirement map, ING-105 row (`ingest/parsers/test_registry.py::test_same_bytes_same_result__ING_105`); Task 15 test list | In Task 15 the test comes right after `tests/ingest/test_decode.py::...`, so an implementer will put it in `test_decode.py`. RDM-203's check of a complete plan would then fail on the path | RDM-203 | Give the test its file path in Task 15 |
| FR-S14 | should-fix | Interfaces `IngestServices` comment ("None ...: the end of the run writes no `embed` job"); Task 30 ("services with no estimator or gate, write no job") | With an estimator bound and no gate, a `free` job needs no consent, but the plan writes none | Spec 04 5.3 steps 2 to 4 | State that only a `cpu-heavy` result needs the gate. With `consent` None a `cpu-heavy` job is not written and a notice is added, and a `free` one is written |
| FR-S15 | should-fix | Task 30 Interfaces ("the job then reads the `record:` details ..., builds the final run report ..., and calls `finish`"); Kill and resume table | In P1 a handler returns a `JobOutcome` and the runner calls `finish` (`storage/worker.py`, `_apply`). A literal reading has the handler call `finish` twice | STO-168 | Say "returns the report in its `JobOutcome`, which the runner passes to `finish`" |
| FR-S16 | should-fix | Phase map (not the plan): section 2, P2 row; P3 "From P2" | (a) The P2 row lists "`index_changes`, `mark_reembed` and the mark reads (P1)" among P2's needs, while 5.1 gives those clauses to P2 and the plan builds them in Task 36 (the reviser's point, confirmed). (b) The same row's "Hands on" names `mask_url`, but spec 15 has `redact_url` (SEC-083). (c) P3's "From P2" line leaves out `ConsentGate.job_gone`, which the plan's carry-forward has P3 bind | `.claude/rules/plans.md`, in-place rule | The coordinator edits the phase map in place (CH row): (a) "`index_changes` (P1); `mark_reembed` and the mark reads are built in P2 (5.1)"; (b) `redact_url`; (c) add `job_gone` |
| FR-S17 | should-fix | Task 30 `test_stage_events_per_batch__ING_295` | ING-295's "Each event is also logged at debug" (choice 12) has no assertion | ING-295 | Assert one debug record per batch event on the logger the spec names |

## 4. Checked and found sound

- **Requirement map.** 181 rows, exactly the phase's IDs (the 177 untested IDs plus DAT-101,
  DAT-104, ING-122 and ING-142), one task per row. Each test is defined in its task's section
  with the row's ID and file. `RDM_203` passes (exit 0).
- **Choice 1 and `ingest/embed_write.py` against spec 04 5.3, ING-251 and TIR-061 to TIR-063.**
  - The step runs only with dense on, for `active` and `building` spaces, after the last
    record checkpoint of a `succeeded` run.
  - Presence means `queued`, or `paused` with no `cancel` pending, and a `running` job does
    not count.
  - The bound is {`chunk_seq`, `artifact_seq_high`, `max_mark_seq()`}, and each id is counted
    once.
  - The `job_id` is fixed before the consent request.
  - `free` is at most 5 minutes; above that the job is `cpu-heavy` and goes through
    `ConsentGate.request` outside any transaction, with `ingestion_handoff` and `eager`
    (TIR-007 table, OPS-020).
  - The answers `approved_told`, `approved`, `pending` and `refused` map to the right state and
    notice. `pending` is written with `needs_consent`, `wait_for = 'cost'` and the
    `approval_id`.
  - Present after all ends the request with `job_gone`. A failed or cancelled run, a
    restore and an import write no job.
  - `enqueue_in`'s consent fields and their `ValueError` match STO-160. `find_present_in`
    matches step 1.
- **Marks (Tasks 10, 27, 36).**
  - Table shape: `mark_seq` `AUTOINCREMENT`, the unique pair, no foreign key.
  - `INSERT ... WHERE NOT EXISTS`, no upsert, every space whatever its `state`, nothing with
    no space.
  - Deletion at `add` (refused included), `copy_vector`, unindexing and space deletion.
  - The reads `marked`, `count_marked` and `max_mark_seq()`, `unmark`, and `Coverage.marked`.
  - No `embed` for a `reembed`-only delta, with the P1 assertion at
    `tests/tiers/test_indexing.py:952` changed red first.
  - The dense-off orphan, apart from FR-S04.
- **Task 30's other tests:** presence, the distinct count across the class line, every consent
  answer, present after all with a real pending approval, the kill and the in-process resume,
  and the ING-031 rerun.
- **Task 8 (SEC-093):**
  - The fixed arguments, the eight per-protocol `never` flags (`ftp` and `ftps` included),
    `GIT_NO_LAZY_FETCH` and the home variables.
  - The M1 command set and the strict `config --get`, with the refused list
    (`rev-parse` and `describe` included).
  - The hostile repository and global configuration under a temporary `HOME`, with
    `protocol.ssh.allow=always`.
  - A planted removal per fixed argument.
- **Task 5 (D-115, D-116, SEC-301):**
  - `CNRI-Python` in `allow`; NOTICE per bundled component.
  - The `pypdfium2` override is checked against `allow` and holds only at its version (tested
    at another version), with a planted package that has neither expression nor override.
  - Copyleft components go to the owner before the lock.
  - The cutoff and `lxml>=6.2.1`.
- **Fingerprint golden vectors (Tasks 4, 37):** both arrays' bytes, the three hex values, the
  whole-float case, `reason` and `disabled`-order invariance, and each other key changing the
  value. These match spec 03 section 4 character for character.
- **ING-295 with STO-162 and STO-168:**
  - `record:<b>` details hold the spans observed by the writing process only.
  - Aggregates for every batch, with spans for the last 20 batches.
  - Details are read before `finish`, and a stale `finish` raises `LeaseLost` and keeps the
    checkpoints.
  - ING-001 is read from both sources.
- **ING-012, ING-017, ING-019 and ING-352** match the committed text.
- **P3 and P4 seams.** They agree with phase map section 1 (P2 waits on no P3 task), with
  P2's Entry, P3's "From P2", 5.1's ING-251, ING-006, ING-290, ING-253 and MOD-075 rows,
  5.2's OPS-088/089 row (`cpu-heavy` consent in P3, CH-055), and P4's ownership of the
  consuming `embed` job (TIR-061, TIR-063 placed in P4). The one exception is FR-S16 (a phase
  map fix).
- **Waves:**
  - Every wave holds at most four tasks, and no two tasks in a wave share a file.
  - Dependencies point only to earlier waves or reviewed units, except FR-01.
  - `storage/worker.py` is 10 in wave 2 and 7 in wave 3. `engine/jobkinds.py`,
    `ingest/__init__.py` and `ingest/job.py` are split across waves 9 and 10.
  - Check-ins C1 to C6 fall two waves apart.
- **Review units** U1 to U28 each have a focus and a model. Every concurrency, crash-safety,
  security and public-interface unit is Opus high (U13 included).
- **The kill-and-resume table** names, for each test, the method, marker, suite, timing key and
  stop. The in-process tests use `requeue_orphaned`, and the child tests use
  `--exit-after-unit`, `LAPSE_S` and `procs.stop`.
- **Error boundaries** each name retry, pause, fail, halt or skip.
- **Derived values** are listed with their refresh and owning task.
- **Carry-forward** (R9-F9, Q-10, Q-11, Q-73, Q-75, R7-N3 and the lessons rows) has a task
  for each item, apart from STO-093 (FR-02).
- Downloads, benchmarks and the network audit go to the coordinator or the owner.
- The plan is written in place.

## 5. CH-057, in flight (advisory)

The uncommitted edits seen in the working tree will touch these parts of the plan once they
are committed. Align the plan after the spec review of CH-057, before wave 2:

- The `embed` bound gains `count`, and the job a `skip` parameter: `EmbedBound`,
  `WriteStepOutcome` and Task 30's tests.
- The bound's `chunk_seq` comes from a new `max_chunk_seq()` on the chunks repository
  (spec 02 section 18). Name the owning task (10 or 36) and its test.
- Step 1's read in one transaction.
- ING-012: when `st_ino` is reported as 0, the resolved paths decide (Task 12 test).
- STO-160 `set_consent_wait` and `settle_consent` (P3; phase map section 5 now "P2, P3").
- OPS-030's enqueue path accepting a `paid` job with `needs_consent` and no reference (P3).
- ING-253's `status` note on a `paused` job (P5).
- New restore and import tests (P5).

## Verdict

Not ready for approval: 3 must-fix (FR-01, FR-02, FR-03) and 17 should-fix findings. Every
re-review must-fix is closed.

## Verification

I checked the revised plan (2,512 lines; the dispositions are in
`docs/plans/reports/m1-p2-plan-revision-2.md`, section 8) against the specs in the working tree
with CH-057 to CH-060 applied (`docs/changes.md` rows 81 to 84).

Commands run (read-only):

| Command | Result |
|---|---|
| `uv run pytest -q tests/docs -k RDM_203` | 7 passed, **exit code 0** |
| `uv run pytest -q --suite docs --suite config --suite pipeline` | 947 passed, 1 failed, **exit code 1**. The failure is `test_m0_order_of_work__RDM_210` (the plan is a draft), as expected |
| `tools/trace_check.py --milestone M1 --phase P2 --phase-map ... --report-only` | 177 untested. The map holds those 177 plus DAT-101, DAT-104, ING-122 and ING-142: 181 rows, no duplicate |
| `tools/spec_check.py` | 0 problems |
| Map script (each row's test defined in its task with the ID and file; every task test carries an ID) | 0 problems |

### Findings of this review

| ID | Closed? |
|---|---|
| FR-01 | **Closed.** Task 28 owns `RATE_KEYS` and `previous_rate(txn)`. `dry_run_report` takes the rate, and the test plants `run_reports` rows. Task 30 writes the keys and Task 31 imports the reader. No same-wave or later-wave dependency remains |
| FR-02 | **Closed.** Both Task 27 tests now carry `STO_093`. STO-093 is in Task 27's requirements, the carry-forward row, the carried clauses and completion check 8 |
| FR-03 | **Closed.** Choice 18 and Task 31 follow ING-290's consent clause (CH-058): the `job_id` is fixed first, `ConsentGate.request` is called outside any transaction with `user_call` or `system` and `one_off`, the job is written with the answer, and a `pending` job gets `after_write` (CH-060). The no-call assertion is gone. `test_cpu_heavy_run_asks_before_its_job_is_written__ING_290` follows ING-290's test clause. The owner-points row records the decision within D-092 |
| FR-S01 | Closed: 2 s `[CAL]` walk budget, a partial estimate stated, and a clock test |
| FR-S02 | Closed: no `git_file` source in M1, so only the key's absence is tested |
| FR-S03 | Closed: `secret_rules_array` is in `security/secrets.py`, encoded with `model.ids.canonical_json`, and the table conversion is in `options_for` |
| FR-S04 | Closed: `orphan(..., drop_marks=...)`; the dense-off orphan keeps the marks (spec 02 section 18 now names it, CH-060); tests in Tasks 36 and 27 |
| FR-S05 | Closed: Task 10 owns the `JobQueue` region of `storage/protocols.py` and `job_queue_contract.py`; File ownership row 10 (W2), 36 (W3) |
| FR-S06 | Closed: `test_write_step_is_fenced__ING_251`, with its planted fault |
| FR-S07 | Closed: `count_wanting_or_marked` (named in spec 02 section 18, CH-060), checked against a brute-force count |
| FR-S08 | Closed: `store_original -> PutResult \| None`; an error-boundary row; `test_original_gone_before_record_commits_not_stored__DAT_054` |
| FR-S09 | Closed: Task 29 calls the picker after discover; the ING-006 row and test moved to Task 29 |
| FR-S10 | Closed: `worker_entry` builds its services from `ingest_fakes.py` and the test plants a space and a vector; the error-class test is in process under `_Runner`, marked `process`; the option is spelled `<unit>` everywhere |
| FR-S11 | Closed: `test_bundled_components_in_register_and_notice__SEC_301`, with planted removals |
| FR-S12 | **Not closed.** The requirement map's ING-003 row (l.2328) still names `test_prepare_opens_no_transaction__ING_003`, although revision report 8.1 says it was changed. Point it at `test_document_commits_in_one_transaction__ING_003` |
| FR-S13 | Closed: Task 15 gives the ING-105 test its path |
| FR-S14 | Closed: with no gate a `free` job is written and a `cpu-heavy` one is not (Interfaces, error boundary, Task 30 test) |
| FR-S15 | Closed: the report goes back in the `JobOutcome` and P1's runner calls `finish` |
| FR-S16 | Closed in the phase map (CH-058): section 2's P2 row, `redact_url`, and `job_gone` in P3's "From P2". A remainder is V-S3 |
| FR-S17 | Closed: one debug record per batch event on `retrellysrag.ingest.job` |

### Agreement with CH-057 to CH-060

- **Spec 04 5.3, the bound and the write step (CH-057, CH-058).** These match:
  - `EmbedBound` gains `count`. The three limits and the count are read in one read
    transaction (spied in Task 30), with `ChunkRepo.max_chunk_seq()` from Task 36 (spec 02
    section 18's chunks repository).
  - `skip` is a list of (id, `max_mark_seq()`) pairs, and an id is held out only while no
    newer mark exists. The end of a run passes an empty `skip`.
  - Step 6 is `ConsentGate.after_write` (`denied` cancels the job, `cleared` clears its
    `approval_id`), with a test and an error-boundary row.
  - Idempotence is claimed only while the first job is `queued` or `paused`. A repeat after a
    crash asks again beside the orphaned request.
  - The `set_consent_wait` and `settle_consent` primitives are carried to P3 (phase map
    section 5: "P2, P3").
- **ING-290 (CH-058 to CH-060).** These match: the order (`job_id`, request outside any
  transaction, write), the answers, `OPS_CONSENT_DECLINED` on refusal, no request for a `free`
  run, the re-read after a `pending` write, and MST-035. Two small wording points are V-S1
  and V-S2.
- **ING-012 (CH-057).** Task 12 falls back to resolved paths when `st_ino` is 0 (monkeypatched
  `os.stat`).
- **Spec 02 section 18 (CH-060).** `orphan`'s `drop_marks` and `count_wanting_or_marked` are
  named in `VectorIndex` and are in the contract suite (Task 36).
- **Waves after the change.** Task 36 (W3) now also owns `storage/chunks.py`, and no other task
  of wave 3 touches it. Every wave still has at most four tasks with disjoint files and
  dependencies only on earlier waves or reviewed units. Check-ins C1 to C6 and units U1 to U28
  are unchanged in shape.

### New should-fix

| ID | Severity | Plan section | What is wrong | Spec or decision text | Suggested change |
|---|---|---|---|---|---|
| V-S1 | should-fix | Interfaces `consent_enqueue_args(outcome) -> tuple[dict, Notice \| None]`; Task 29 `test_consent_answer_maps_to_enqueue_arguments__ING_251__ING_290` ("with `TIR_EMBED_QUEUED` or `OPS_APPROVAL_PENDING` as the notice"); Task 31 uses it | The helper returns `TIR_EMBED_QUEUED` for `approved_told`. That notice is the `embed` job's (spec 04's notice table). An `ingest` or `sync` start that shares the helper would attach the wrong notice to its result. ING-290 asks only that the result state the estimate | TIR-061; ING-290: "for a `cpu-heavy` run the result states the estimate" | Leave the `approved_told` notice to the caller: return only the enqueue arguments, plus `OPS_APPROVAL_PENDING` for `pending`. Task 31's test then asserts that no `TIR_EMBED_QUEUED` appears in an ingest result |
| V-S2 | should-fix | Choice 18 ("`approved_told` ... or an elicited `approved` gives a `queued` job ..., carrying the answer's `consent_ref`"); Task 31 test ("its job is `queued` with the estimate stated and the answer's `consent_ref`") | An `approved_told` answer records nothing and so has no `consent_ref` (CH-059). Read literally, the test expects a reference that the bound gate never gives | ING-290 (CH-059): "carrying the answer's `consent_ref` when it has one" | Say "when it has one". In the 10-minute case, assert `consent_ref` is null; assert the reference only for an elicited `approved` |
| V-S3 | should-fix | Phase map (not the plan), P3's "From P2" line | The line names `job_gone` but not `ConsentGate.after_write`, which the plan's carry-forward has P3 bind over `settle_consent` (write step 6, ING-290's re-read) | `.claude/rules/plans.md`, in-place rule | Add `after_write` to the line (CH row) |

No new must-fix: no build gap, map error, wave conflict or test without power was found.

Verdict: ready for approval once FR-S12 is fixed or accepted. 0 must-fix remain; 4 should-fix
are open (FR-S12, V-S1, V-S2, V-S3).

## Audit (coordinator)

| Finding | Outcome |
|---|---|
| FR-01 to FR-03 | Fixed in the plan; FR-03's spec side is CH-058 and CH-060 |
| Should-fix FR-S01 to FR-S17 | Fixed in the plan (revision report, section 8); FR-S16 in the phase map (CH-058) |
| FR-S12, V-S1, V-S2 | Fixed in the plan by the coordinator (CH-062) |
| V-S3 | Fixed in the phase map (CH-061) |

No must-fix remains; the plan stays inside the approved specs and decisions, so the coordinator approves it (CH-062) and tells the owner.
