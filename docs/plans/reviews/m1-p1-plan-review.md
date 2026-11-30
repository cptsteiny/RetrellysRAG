# Plan review: M1 phase map and P1 plan (storage and records)

| | |
|---|---|
| Documents | `docs/plans/2026-11-29-m1-phases.md`; `docs/plans/2026-11-29-m1-p1-storage-core.md` |
| Reviewer | `plan-reviewer`, 2026-11-29 |
| Commands run | `uv run python tools/trace_check.py --milestone M1 --report-only` (1,009 M1 IDs, 993 untested); `uv run python tools/spec_check.py` (no problem). Scratch scripts checked the phase map's section 4 against spec 16 and the P1 requirement map against the task text |

## Summary

The phase map is mechanically complete: the 128 rows of section 4 give each of the 1,009 M1
IDs to exactly one phase, every row count matches, and the totals add up. Section 5 lists
every M0-placed `parts` row with an M1 clause, and section 6 places every item of
`m0-lessons.md` section 2. The seven-phase order is sound in its main idea, but two
dependencies between phases are wrong: P3's approvals and consent need P5's audit-trail
writer, and P2's chunking needs P3's sizing tokenizer and corpus creation.

The P1 plan is detailed and mostly matches spec 02. Its 90 map rows equal the phase's IDs,
and each named test appears, with its ID, in the Step 1 of the task the row names. Choice 1
is sound. Choice 2 has a hole: the lease's heartbeat thread can free `worker.lock` while the
runner thread is still writing a vector file. Choice 3 has one too: a crash after the move
leaves a successor's original in `tmp/`, where `collect_tmp` deletes it after 24 hours.
Choice 4 reverses a sentence of STO-253, and the owner should be told. Other must-fix
problems: the map rows' backticks break the completion check, one wave has a task that
depends on another task in the same wave, two review units are reviewed only at phase close
although later tasks build on them, the keyword rebuild loses changes committed between its
units, and seven P1 requirements have clauses that only later phases can test but no later
phase is named for them.

No Task 1 clarification changes a decision.

| Severity | Count |
|---|---|
| must-fix | 9 |
| should-fix | 15 |
| note | 3 |

## Findings

### PR-1 (must-fix) P1 plan, Requirement map, and Task 2: backticked cells fail the row check

| | |
|---|---|
| Where | Requirement map (82 of 90 rows); Task 2 ("The row check of a plan whose status is complete reuses `map_row_problems` unchanged"); Completion check 2 |
| Evidence | `tests/docs/test_roadmap_rules.py::map_row_problems` takes the third cell as it is, splits it on `::`, and checks `tests_root / relative` with `path.is_file()`. A cell such as `` `storage/test_chunks.py::test_…` `` gives the relative path `` `storage/test_chunks.py ``, so every backticked row reports `no file …`. The M0 plan's rows have no backticks. Eight P1 rows (STO-032, STO-153, STO-155, STO-341 to STO-346) have none |
| Fix | Remove the backticks from the map cells, or have Task 2 strip them in both `map_row_problems` and `phase_plan_problems`, with a planted test for a backticked row |

### PR-2 (must-fix) P1 plan, waves: Task 15 depends on Task 14 inside wave 2

| | |
|---|---|
| Where | Execution order, wave 2 (13, 14, 15, 16); Task 15 Step 1 |
| Evidence | Task 15 Step 1: "(chunks inserted with `ChunkRepo` from Task 14)". `grounding_chunk` and `valid_context_prefix` read placements and ordinals that Task 14's repository writes. Skill section 3: tasks in a wave "depend only on earlier waves". Task 16 avoids this by seeding through `maint_fixtures` |
| Fix | Have Task 15 seed chunks and placements with direct SQL (`seed_document`) as Task 16 does, or move Task 15 to wave 3 |

### PR-3 (must-fix) P1 plan, review units: connected work starts before its unit is reviewed

| | |
|---|---|
| Where | Review units R5 (8, 10, 11, 12; "Before: phase close"), R7 (19, 20; "phase close"), R2 (7, 9; "phase close"); waves 4 to 6 |
| Evidence | CLAUDE.md rule 11: "a `code-reviewer` sub-agent reviews it adversarially before the next connected unit starts". Task 18 (wave 4) consumes Task 8's `os_lock_held`, `file_writes_allowed` and `on_os_lock`; that is the core of choice 2. Task 21 (wave 6) consumes Task 8's hook list, Task 10's busy-requeue rule and Task 20's `history_unsearchable_handler`. Task 10 consumes Task 7's `STO_DB_BUSY` after the reopen budget. Task 20 builds `commit_ctx` over Task 17's `SqliteVectorIndex`, but R6 is reviewed only "before Tasks 21, 23" |
| Fix | Review Task 8 (or all of R5) before wave 4 starts Task 18. Review R5 and R7 before Task 21. Review R6 before Task 20, or limit Task 20's use to the protocol methods and say so |

### PR-4 (must-fix) Choice 2 and Tasks 8, 18: the lock can be freed during a file write

| | |
|---|---|
| Where | Choices row 2; Task 8 (choice 2 behaviour; "Release and `_drop` wait for a running hook thread"); Task 18 ("a per-corpus `threading.Lock` in `vecfile` serializes file writes of one process") |
| Evidence | Choice 2 rests on "The operating-system lock has one owner at a time, so two processes never write one file". In M0's `storage/lease.py`, `_mark_lost` is called from the heartbeat thread and runs `_drop`, which calls `held.lock.release()` without waiting for the runner thread. Spec 02, Heartbeat: "It does not wait for the runner thread, which may then be inside a write transaction". Take the case of Task 18 test (c). A resumed stalled holder A passed its checks and is inside `publish`. Its heartbeat thread finds zero rows and frees `worker.lock`. B's next heartbeat takes the lock, runs `vector_file_checks` (tombstones, sweep) and publishes, all while A's runner is still writing rows and the `seq` and counter words. STO-343: "do not … overwrite or append to a file a successor references". The planned test (c) runs these steps one after another, so it would not catch the race |
| Fix | In Task 8, have `_drop` and `release` take the vecfile per-corpus write lock (through a hook such as `before_lock_release`, which Task 18 registers) before they free `worker.lock`. In Task 18, re-check `os_lock_held(lease)` under that same lock immediately before each write. Add a test in which the heartbeat-time loss happens while a stand-in writer blocks inside the write lock, and assert that `lock_proc` cannot take `worker.lock` until the writer returns |

### PR-5 (must-fix) Choice 3 and Task 22: a crash after the move loses a successor's original

| | |
|---|---|
| Where | Choices row 3; Task 22 steps 2, 5 and 6; Task 21 "Acquire checks on `on_acquire`" |
| Evidence | STO-343: "leaves no file the successor references deleted". The case is this. A stalls after its fence check. Successor B commits V2, whose `put` kept the existing object O (STO-140). A resumes and moves O to `tmp/purge-…`. A is then killed before step 5 moves the file back. O is now missing for V2 until `recover_moved` runs, which happens only at B's next purge or the next lease start. M0 registers `Maintenance.collect_tmp_hook` on `on_acquire`, and Task 21 *appends* `recover_moved` after it. `collect_tmp` deletes every file in each corpus's `tmp/` older than 24 h (STO-279), and it runs at every lease start of any corpus and inside `collect_orphans`. So once the file is 24 hours old it is deleted before `recover_moved` can put it back, and the original of a current version is lost (D-016). The `os.utime` refresh protects only a purge that is still running |
| Fix | Make `collect_tmp` skip `tmp/purge-*` files, which only `recover_moved` handles. Run `recover_moved` before `collect_tmp` at acquire. Have `collect_orphans` and `check_corpus` run or report `recover_moved`. Add a test: A is killed after its move, 25 hours pass (fake clock), and a lease start of the same or another corpus restores O. Task 1's STO-143 and STO-279 edits must say this |

### PR-6 (must-fix) P1 plan, Task 21: the keyword rebuild misses commits made between its units

| | |
|---|---|
| Where | Task 21, `rebuild_keyword_index` |
| Evidence | Units are "batches of 1,000 index ids in `chunk_seq` order", each written into `chunk_fts_new` in its own checkpoint, and the swap only renames the tables. STO-165: at a checkpoint the runner yields to a higher-priority queued job, and "Ingestion outranks embedding backfill". TIR-028: these jobs are `background` priority unless the switch is eager. Ingestion or propagation that runs in between writes `chunk_fts` and `chunk_trgm` through `index_changes`, not the `_new` tables. A chunk that becomes unindexed in a unit already done keeps its row in `chunk_fts_new`, which breaks STO-093 ("A keyword row exists if and only if the chunk is `indexed`"). With the external-content `chunk_trgm` of choice 1, a row left over for a chunk whose row is later deleted can no longer be removed with the FTS5 `delete` command, which needs the old text, so the index stays wrong. STO-283's "No content job runs meanwhile" does not hold under preemption |
| Fix | Pick one and test it: (a) while `chunk_fts_new` exists, `index_changes` also writes and removes its rows (and `chunk_trgm_new`'s); or (b) the swap transaction reconciles, deleting `_new` rows of chunks no longer indexed and adding rows for chunks indexed since the unit that covered them; or (c) the job is never preempted, and say so in STO-283. Add a test in which a supersession commits between two units and the swapped table holds exactly the indexed set |

### PR-7 (must-fix) P1 plan, Requirement map: clauses that need later phases are planned as whole

| | |
|---|---|
| Where | Rows DAT-280, DAT-074, DAT-144, DAT-164, DAT-073, STO-153, CFG-037 (and TIR-029's "returned only as `artifact` candidates") |
| Evidence | Skill section 3: "check placement clause by clause". DAT-280: "A non-empty audit, a dropped item (DAT-250, DAT-252) and `quote_mismatch` log at error … An origin lookup failure logs at debug … Each verification stage emits one telemetry event". P1 tests only the propagation lines; the rest belongs to P2 and P4. DAT-074: "Turning it off enqueues a job". No task enqueues it (P1 has only the handler), and nothing tests the enqueue. DAT-144: "Its evidence item has `kind` `derived` (MST-080)" (P4). DAT-164: "in which case they carry `verification` `stale`" (P4). DAT-073: `original_stored` (P2 backfill, P5 restore) and `original_purged` (P5 purge). STO-153: dropping result-cache entries, prepared plans and TIR-275's caches (P4). CFG-037: "`config get` and `explain` show both kinds as read-only entries" (P3). Once P1's tests carry these IDs, the trace check shows them as covered, and no later phase is required to test the remaining clauses |
| Fix | Add a table to the phase map, beside section 5: "Clauses of P1 IDs tested in a later phase". Each row gives the ID, the clause and the phase (P2, P3, P4 or P5). The later phase's plan maps a test for each clause. For DAT-074, say which phase enqueues the job when the key turns off (P3's `config` and `corpus_configure` writes) |

### PR-8 (must-fix) Phase map: P3 needs the audit trail, which is placed in P5

| | |
|---|---|
| Where | Phase map section 1 (P3 depends on P1 only, P5 on P3); section 4 rows `P5 OPS 090 281`, `P3 OPS 020 089` |
| Evidence | OPS-032 (P3): "Each decision writes an audit event … and the job stores the event's `event_id` as its `consent_ref` … if it cannot be written after the retries of OPS-093, the job is refused". OPS-030 (P3): the `consent_ref` *is* an audit `event_id`. OPS-084 (P3): expiry writes "the audit event `approval.expired`". OPS-086 (P3): "Every state change writes an audit event (OPS-090)". OPS-087 (P3): each pre-approved call "writes an audit event". The trail's rules are OPS-090 to OPS-094 (P5): the actions table, the actor fields, the content rules, write in the same registry transaction with 3 retries, append-only with a retention sweep. P3 therefore needs a P5 capability (RDM-101's rule within M1) |
| Fix | Move the audit-trail writer, OPS-090 to OPS-093 and the repository part of OPS-094, to P3 (or to P1 beside `audit_events`). Leave the retention sweep and the CLI `audit` report (PLG-264 to PLG-266) in P5. Update the counts and section 2 |

### PR-9 (must-fix) Phase map: P2 needs P3's tokenizer, corpus creation and estimates

| | |
|---|---|
| Where | Section 1 (P2 depends on P1 only), section 2 (P2 needs "The document commit and propagation; the corpus layer …; `index_changes`") |
| Evidence | ING-006 (P2): "Chunk size is counted with the corpus's fixed sizing tokenizer (MST-127, `ingest.chunk.tokenizer`), set when the corpus is created (MOD-075). The embedder is picked by spec 09's `pick_embedder` once the first ingestion has sized the corpus". MST-127 (P2) needs the tokenizer fixed "when the corpus is created", which is COR-010 (P3). MOD-075 (P3) and MOD-252's `tokenizers` package (P3) supply the counter. ING-290 (P2): the first-run estimate uses "the embedding rate of the hardware timing results (MOD-064)" (P3). The map records the reverse waits (P3 on P2's `scan`) but not these |
| Fix | In section 3, P2, name the P3 tasks P2 waits on (sizing-tokenizer fixing at creation, `pick_embedder`, `estimate`), as the entry rule allows. Or move MOD-075, MST-127's creation clause and the `tokenizers` dependency to P2, with the `chars4` fallback of spec 03 as the P2 default. State the order in section 2 |

### PR-10 (should-fix) Owner points 1 and 4: framing

| | |
|---|---|
| Where | P1 plan "Owner points for stop 1" rows 1 and 4; phase map section 8 |
| Evidence | Row 1 argues "no alternative exists for the mapped exact search of D-031". The stronger fact is missing: P3's runtimes `onnxruntime`, `model2vec` and `fastembed` (MOD-252, D-053) depend on `numpy`, so declining it blocks M1's dense path whatever storage does. `numpy` is not in `uv.lock` today. Row 4 proposes "pairs sorted and distinct", but spec 01 section 8.1 says "SHA-256 over the sorted (`input_id`, `input_hash`) of all links". Duplicate pairs (one input with two roles) are dropped under the proposal and kept under the literal reading |
| Fix | Add the transitive-dependency fact to row 1 and to phase-map question 1. In row 4, state that "distinct" departs from "of all links" and why (a link's role does not change the inputs' content) |

### PR-11 (should-fix) Choice 4: present it as a change to STO-253 and fix two side effects

| | |
|---|---|
| Where | Choices row 4; Task 4 (`may_migrate`, read path); Task 1 row "02, STO-253, open point 17"; owner point 3 |
| Evidence | STO-253: "A read-only open never migrates: it opens the older database as it is". Choice 4 makes a read open migrate. Open point 17 allows that option, but the owner should see that a stated sentence is being reversed. The read path calls the waiting `open_for_write`, so the first query after an upgrade can wait up to 60 s on `migrate.lock` and on a full backup copy of a large `corpus.db`, which goes against the intent of STO-346 and STO-271 ("A log failure never fails or slows a query"). `may_migrate` false "when the registry is read-only" refuses queries over older corpora, although migrating `corpus.db` writes nothing to the registry. STO-034: "With a read-only registry a process still answers queries" |
| Fix | Name the reversal in owner point 3 and in Task 1's STO-253 edit. Decide on the query-path wait: the query fails fast with a retryable code and a background migration is requested, or the wait is accepted and the owner told. Base `may_migrate` on the corpus file's writability, not the registry's |

### PR-12 (should-fix) Task 1: the spec edits miss two places choice 2 and choice 3 change

| | |
|---|---|
| Where | Task 1 Step 1 table |
| Evidence | Section 12, Acquire step 6, says that at acquire "for each space with a vector file, queue a rebuild … tombstone stale vector ids … delete files numbered above the current generation". Under choice 2 these run in `on_os_lock`, later, for a holder without the lock. STO-195's test text ("appends nothing to a vector file") and STO-198's list of file writes need the same reading. STO-279 needs the `purge-*` exception of PR-5 |
| Fix | Add rows for section 12 step 6, STO-195 and STO-198 (choice 2), and for STO-279 and STO-282 (PR-5) |

### PR-13 (should-fix) Task 12: an expired request can be approved

| | |
|---|---|
| Where | Task 12, `decide(..., now=None, ttl_hours=None)`; test `test_expired_request_cannot_be_approved__STO_032` ("`decide` without `now` keeps the plain CAS (M0 callers)") |
| Evidence | STO-032: "Expiry is derived on read"; OPS-084: "a request past its `expires_at` is listed as `expired` by every reader". M0 has no `decide` caller (`grep` finds only `record_pending_approval`), so the optional arguments serve no one and let P3 approve an expired request by omission |
| Fix | Make `now` and `ttl_hours` required in `decide` (or read the TTL from a required argument), and drop the plain-CAS clause from the test |

### PR-14 (should-fix) Task 16: `LIKE … ESCAPE` may bypass the trigram index

| | |
|---|---|
| Where | Task 16, `trigram_search` ("with `%`, `_` and `\` in the substring escaped (`ESCAPE '\'`)"); test `test_fts5_contentless_delete_rename_and_trigram_like` |
| Evidence | SQLite offers a `LIKE` to a virtual table's `xBestIndex` only as a two-argument function. `LIKE` with `ESCAPE` has three, so the planner may scan the whole table, reading every chunk's text through the external content. The test's `EXPLAIN QUERY PLAN` check uses `LIKE '%SONDecodeErr%'` without `ESCAPE`, so it would pass while the real statement scans. Substrings with `_` are common in code |
| Fix | Run the plan check on the exact statement `trigram_search` issues. If `ESCAPE` disables the index, use the unescaped form when the substring holds no `%` or `_` and handle the other case explicitly (for example `GLOB` with a case-folded pattern, or a `MATCH` prefilter), and record the probe in choice 1 |

### PR-15 (should-fix) Task 19: TIR-026's "always names `embed`"

| | |
|---|---|
| Where | Task 19 behaviour 6 and 7; test `test_delta_jobs_embed_and_eager_only__TIR_026` ("dense on with no fingerprint: no `embed`") |
| Evidence | TIR-026: "it always names `embed` when `index.dense` is on and a chunk wants a vector". RDM-110 (3): "the embed job waits for [the floor's download approval]; keyword search does not", so the embed job exists before any model is on disk. If no fingerprint exists until the download, P2's ingestion enqueues nothing and the first-use flow has no embed job to wait |
| Fix | State where the fingerprint comes from before the download (the catalogue entry of the assignment, MOD-240), or have `index_changes` name `embed` whenever dense is on and the chunk has no vector. Align the test |

### PR-16 (should-fix) Task 21 and Task 18: cost class, priority and estimate of P1's jobs

| | |
|---|---|
| Where | Tasks 18 and 21 (enqueue of `rebuild_vector_file`, `rebuild_keyword_index`, `collect_orphans`, `history_unsearchable`) |
| Evidence | TIR-028: each job has "a cost class, an estimate before it runs … Priority is `background` unless …"; `rebuild_keyword_index` is `free`, and `normal` when `index.lexical` turns on. D-092: a long `cpu-heavy` job asks first. The plan never says which class or priority its enqueues use |
| Fix | State the class, priority and estimate of each enqueue, and add them to the tests |

### PR-17 (should-fix) P1 tests carry P2 IDs

| | |
|---|---|
| Where | Task 13 (`test_date_candidates_never_edited__DAT_092`, `test_secret_findings_replaced_and_deleted__DAT_060`); Task 14 (`test_tables_and_cells_round_trip__ING_140`) |
| Evidence | DAT-060, DAT-092 and ING-140 are P2 IDs (map rows `P2 DAT 059 060`, `081 092`, `P2 ING 040 350`). The trace check counts any test that names an ID, so P2's phase trace would show them covered by repository tests while ingestion does not yet produce secret findings, date candidates or table cells |
| Fix | Name these tests with P1 or M0 IDs only (STO-257, DAT-003), or state in the phase map that P2's plan maps its own ingestion tests for them |

### PR-18 (should-fix) Review unit R4: model choice

| | |
|---|---|
| Where | Review units, R4 (Task 16, Sonnet high); Model table, Task 16 (Sonnet high) |
| Evidence | Skill section 3: "Opus at high effort for concurrency, crash safety, security and public interfaces". Task 16 implements the `KeywordIndex` protocol and its contract suite (STO-320), and with choice 1 a wrong delete order leaves an FTS5 external-content index that cannot be repaired short of a rebuild |
| Fix | Review R4 with Opus at high effort |

### PR-19 (should-fix) P1 plan: references a later reader cannot resolve

| | |
|---|---|
| Where | 18 mentions of "Issue N" or "Issues, item N" (Tasks 4, 5, 6, 15 to 21); Task 10 ("subsection 'For Task 4' at the end of this section"); Task 5 key table; File ownership note on `config/registry.py` |
| Evidence | The "Issues" list exists only in the untracked `docs/plans/drafts/m1-p1-section-*.md`. Task 10's subsection is in Task 4. Task 5's key table is split by a blank line, and it lists `data.text.compression_level` among "the keys … that M0 does not register" while saying it is an M0 key. File ownership says `config/registry.py` is changed by "5, 6 if it needs the `Aq` flag", but Task 6's file list omits it |
| Fix | Inline each referenced issue as one sentence (or add an "Issues" appendix and commit it). Fix the Task 10 pointer and the Task 5 table. Settle whether Task 6 owns `config/registry.py` |

### PR-20 (should-fix) Phase map: M1-placed `parts` rows are not listed

| | |
|---|---|
| Where | Phase map section 5 (M0-placed parts only) |
| Evidence | Spec 16 section 11 marks these M1 rows `parts` with a later clause: ING-032, ING-043, ING-061 (URL and git, M7: P2); MST-089 (`dropped`, M4), TIR-007 (`paid`, `delegated`, M4), TIR-062 (M3), TIR-105, TIR-275, QRY-040, QRY-077 (rerank fields, M2), QRY-078 (P4); COR-084 (M2), OPS-039, OPS-088 and OPS-089 (kinds `consent` and `cloud_permission`, M4), SEC-112 (M3), SEC-116 (M5) (P3); OPS-156's `before_drop_asset` reason (M4, P5); API-071 to API-098, API-100, API-101, the row `API 183-999` and PLG-265 (P6); STO-153 (graph, M5; P1) |
| Fix | Add a short table listing each row, the clause left to a later milestone and the phase that delivers the M1 part, so each phase plan marks it |

### PR-21 (should-fix) Phase map: four inconsistencies in the phase details

| | |
|---|---|
| Where | Section 3, P2 "From P1", P3 "From P1"; section 4 |
| Evidence | (a) P2 "From P1": "ingestion enqueues only job kinds that … `production_kinds()` registers". `embed` (ING-251) is P4's kind, so P2 could not enqueue it. (b) P3 "From P1" says P3 adds `data.permissions.enforce` (SEC-222), but SEC-222 is placed in P5. (c) DAT-076's age rule ("non-current longer than `retention_days`") needs a periodic trigger; no phase names it (sync only covers sources that change). (d) COR-040 (P3) shows the snapshot count and "removes the corpus's snapshots", which needs P5's snapshot storage |
| Fix | (a) Exempt M1 kinds that later phases of M1 register, or let P2 test the queued row. (b) Put SEC-222 and its switch in one phase. (c) Place the expiry trigger (P2 sync plus a sweep in P5). (d) Record COR-040's wait on P5, or move the snapshot clause |

### PR-22 (should-fix) Kickoff and ask-first list

| | |
|---|---|
| Where | Kickoff "Stage B onward" ("When P6 is done, run M1's completion checks"); kickoff stage A's six-phase table; phase map section 7 |
| Evidence | The map has seven phases with release in P7. Section 7 lists no step that installs the plugin into Claude Code (`claude plugin marketplace add`, `claude plugin install`) on the owner's machine for P6's packaging checks or P7's first-use runs. CLAUDE.md rule 8 covers installs outside the uv environment |
| Fix | Update the kickoff's text to seven phases (the state table already has P7). Add "installing the plugin into a host on the owner's machine" to section 7 as ask first |

### PR-23 (should-fix) P1 plan: error classes that are still missing

| | |
|---|---|
| Where | Error boundaries table; Tasks 18, 21 |
| Evidence | (a) `rebuild_vector_file` without `worker.lock` "re-enqueues itself with `not_before` one `election_poll_s` later" with no bound, so a holder stalled for hours adds a job row every 30 s. (b) Vector append and tombstone classify only `STO_DISK_FULL`; another `OSError` (EIO, a Windows lock violation) has no class. (c) `collect_orphans` deleting an originals object can meet a Windows sharing error; only the vector unlink is classified |
| Fix | (a) Back off (double the wait up to a cap) or keep one deferred job. (b) Class other `OSError`s: log, skip the publish, let the delta serve, rebuild on the next check. (c) Apply the file retry rule (STO-140) and report a failed deletion as kept |

### PR-24 (should-fix) Task 23: `set_corpus_path` writes without the lease

| | |
|---|---|
| Where | Task 23, `set_corpus_path(…, lease=None)` |
| Evidence | The call raises the old database's epoch "with `lease` a lease-carrying write", and otherwise as a plain write. STO-053 lists the writes any process may make, and an epoch raise for relocation is not among them |
| Fix | Require the lease (P5's restore takes it, OPS-161), or add the relocation raise to STO-053's exceptions in Task 1 |

### PR-25 (note) Spec 16: RDM-102 and PLG-912

RDM-102 speaks of "the M0 parts of PLG-905, PLG-906 and PLG-912", but the row `PLG 912 912 M0`
is not marked `parts`. This has no effect on M1; it is worth a wording fix at the next spec 16
change.

### PR-26 (note) Task 1, STO-346 row

The clarification lets the query path create a missing query log, which runs script `0001`
there. STO-346 says "A pending migration of the query log runs at process start, never on the
query path". The reading is reasonable (version 0, no backup), but it changes a stated
clause. Include it in owner point 3.

### PR-27 (note) Phase map: the seven-phase departure is sound

The kickoff put models with retrieval and query (P3) and corpora with operations (P4). The
map's order puts corpora, configuration and models (P3) before query (P4), and moves
evaluation out of interfaces. That follows real dependencies: QRY needs `resolve_subscriptions`,
`check_access` and the layers, and the query log needs the pipeline. Phase sizes (P3 at 232 IDs)
are acceptable given open point 1. The two dependency errors are PR-8 and PR-9, not the shape.

## Checked and found sound

- Section 4 covers each M1 ID once; every row's count and the totals (90, 178, 232, 167, 172,
  157, 13; 1,009) agree with spec 16 (scratch script over `spec_check.milestone_ids`).
- Section 5 lists every M0-placed `parts` row with an M1 clause (DAT-003, STO-151, STO-255,
  STO-320, CFG-053, CFG-900, CFG-903, CFG-906, API-180 to API-182, PLG-905, PLG-906), and
  CFG-057's clause is correctly left in M4.
- Section 6 places every item of `m0-lessons.md` section 2; the P1 carry-forward table holds
  the P1 items (STO-341 to STO-346, STO-255, STO-320, STO-151, CFG-053, migration headers,
  R-54, R-30, R-25, the `numpy` register entry).
- About 75 IDs sampled across all prefixes, including every row of section 4's "Placement
  choices" table. Placements of MST-002, MST-070, MST-074, MST-075, the P7 benchmarks, PLG-168,
  DAT-057, DAT-058, CFL-006, SEC-042, SEC-100, MST-001 and MST-127 (apart from PR-9) follow the
  owner specs.
- Section 7 and the P1 plan mark the numpy and lxml answers, downloads, benchmarks, manual
  runs, the public repository and the release as ask first. No P1 test downloads a model or
  runs a benchmark (STO-122's latency is left to P7).
- P1 requirement map: 90 rows equal the P1 IDs. Every named test appears in its task's Step 1
  and carries its ID. One task per row.
- File ownership: apart from PR-2's dependency, the tasks of each wave touch disjoint files.
  Files changed by several tasks change in different waves; the Task 21 exception is recorded.
- Interfaces consumed from M0 exist as described: `Migrator` (`known`, `pending_rebuilds`,
  `_apply_script`, `_initialize`, `_thread_lock`, `LOCK_TIMEOUT_S`, `free_bytes`),
  `inspect_database`, `_apply_settings`, `_sleep`, `storage_error`, `is_disk_full`, `durable.py`,
  `lock_for`, lease internals (`_SELECT_ROW`, `_Held`, `_corpus_values`, `_release_row`,
  `_drop`), `worker._wal_checkpoint`, `_Leave`, `JobOutcome`, `DirOriginalsStore.purge`,
  `Maintenance.collect_tmp`, `copy_consistent`, config `parse_user_bytes`, `LoadedLayer`,
  `IgnoredKey`, `held`, `_resolve`, `KeySpec`, `default_registry`, `STORAGE_RESULT_TYPES`,
  `PROTOCOL_NAMES`, `read_only_file`, `suspend_tree`, `stop`. `wait_for` does not exist yet;
  Task 7 adds it, and the later tasks that use it depend on Task 7.
- Choice 1: `chunks.text` is a plain `TEXT NOT NULL` column in `0001_base.sql`. Propagation
  removes keyword rows (step 4) before it deletes chunk rows (step 9), and an external-content
  table fits D-031. Choice 2's exact-search rescoring is sound given `AUTOINCREMENT` ids and a
  single writer (PR-4 aside). The corpus layer follows CFG-110, CFG-116 and CFG-352 and D-105.
  SEC-220's chmod after creation is never wider than the requested mode at any moment.
- Task 1's clarifications change no decision (D-031, D-051, D-016 through DAT-077, D-101 to
  D-106 checked). The owner points list numpy, lxml, Task 1 and the `input_fingerprint`
  encoding, the last framed as a decision because it freezes like D-101 (framing details in
  PR-10, PR-11, PR-26).
- Tests that race processes use `wait_for`, margins of seconds, `finally` clean-up and branch
  by platform without skipping. The slow tests are marked.

## Audit (coordinator, 2026-11-29)

Each finding was checked against the plan, the specs and the M0 code. PR-14 was reproduced
with an in-memory probe on SQLite 3.53.1 (`LIKE … ESCAPE` plans as `INDEX 0:`, a full scan;
plain `LIKE` as `INDEX 0:L0`). PR-9 was confirmed: M0 writes no `sizing_tokenizer` row.
All findings hold. The P1 plan's fixes were applied by a `general-purpose` agent (Opus, high)
from the rulings below; the phase map and kickoff fixes by the coordinator.

| Finding | Outcome |
|---|---|
| PR-1 | Fixed: map cells carry no backticks |
| PR-2 | Fixed: Task 15 seeds chunks with its own SQL helper |
| PR-3 | Fixed: review units R1 to R10, each reviewed before the tasks that build on it; waves' dependencies follow |
| PR-4 | Fixed: Task 8's `before_lock_release` hooks run before `worker.lock` is freed; Task 18 holds its per-corpus write lock per file mutation and re-checks `os_lock_held` under it; tests added to Tasks 8 and 18 |
| PR-5 | Fixed: `collect_tmp` skips `tmp/purge-*`; `recover_moved` runs first at acquire and in `collect_orphans`; `check_corpus` reports a moved object; 25-hour fake-clock test in Task 21; Task 1 rows for STO-143, STO-279, STO-282 |
| PR-6 | Fixed: dual writes to the `_new` tables during a keyword rebuild, bounded by the ids at its start and `covered_upto` (Tasks 19, 21); test of a supersession and a removal between units; Task 1's STO-283 row |
| PR-7 | Fixed: phase map section 5.1 lists ten clauses tested in a later phase; the P1 plan's map preface points to it |
| PR-8 | Fixed: OPS-091 to OPS-094 and OPS-096 (the audit writer) moved to P3; OPS-090, OPS-095, OPS-097 stay in P5 |
| PR-9 | Fixed: MOD-075 moved to P2 with spec 03's `chars4` fallback; P2's calls of `pick_embedder` and `estimate` wait on named P3 tasks (phase map section 3) |
| PR-10 | Fixed: owner question 1 gains the transitive dependency of P3's runtimes; the `input_fingerprint` proposal follows spec 01's literal reading (duplicates kept), with "distinct" as the alternative |
| PR-11 | Fixed: choice 4 tries the migration without waiting; a held lock gives the retryable `STO_DB_BUSY`; writability of the corpus file decides; the reversal of STO-253's sentence is owner question 4 |
| PR-12 | Fixed: Task 1 rows for section 12 step 6, STO-195, STO-198, STO-279, STO-282, STO-283 |
| PR-13 | Fixed: `decide` requires `now` and `ttl_hours` |
| PR-14 | Fixed: unescaped `LIKE` plus an exact case-folded filter; the plan test runs on the issued statement; the probe recorded in choice 1 |
| PR-15 | Fixed: `embed` is named whenever dense is on and a chunk has no vector, assigned fingerprint or not |
| PR-16 | Fixed: class `free`, priority `background` and a row-count estimate for each P1 job, asserted at enqueue |
| PR-17 | Fixed: the three repository tests carry STO-257, not P2 IDs; the phase map says P2 maps its own ingestion tests |
| PR-18 | Fixed: R4 on Opus, high |
| PR-19 | Fixed: references inlined; Task 10's pointer, Task 5's key table and Task 6's files corrected (Task 6 does not change `config/registry.py`) |
| PR-20 | Fixed: phase map section 5.2 lists the M1 `parts` rows with their later clauses |
| PR-21 | Fixed: (a) P2 enqueues M1 kinds whose handler comes later in M1; (b) SEC-222's switch placed in P5 with SEC-222; (c) age-based expiry at ING-274 (P2), a housekeeping sweep decided by P5; (d) COR-040's snapshot clause in section 5.1, tested in P5 |
| PR-22 | Fixed: the kickoff points to the seven-phase map and runs M1's checks after P7; installing the plugin into a host on the owner's machine is ask first (section 7) |
| PR-23 | Fixed: one deferred `rebuild_vector_file` per space with a doubling wait (600 s cap `[CAL]`); other `OSError`s on append or tombstone skip the publish; originals deletion by `collect_orphans` uses STO-140's retry rule |
| PR-24 | Fixed: `set_corpus_path` requires the lease |
| PR-25 | Deferred: a wording fix of spec 16's RDM-102 and the PLG-912 row at the next spec 16 change; no effect on M1 |
| PR-26 | Fixed: owner question 4 |
| PR-27 | No action |

Additions the fix agent made to apply the rulings: a `table` keyword on
`KeywordIndex.add` and `remove` (Task 5) and `rebuild_state` (Task 16) for PR-6; FTS5 shadow
tables mapped to their parent by exact suffix in Task 10, so `chunk_fts_new` stays outside
the visible set; the no-wait open owned by Task 4 for PR-11, with Task 11 adding
`migrate=False` and `MigrationPending`; `before_lock_release` as a module-level list for
PR-4; priority constants and `row_estimate` in `storage/jobs.py`, owned by Task 18, for
PR-16.
