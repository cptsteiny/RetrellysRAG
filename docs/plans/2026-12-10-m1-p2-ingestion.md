# M1 Phase 2 Implementation Plan: Ingestion

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking. In this repository the `implementer` agent carries one task, test first; the coordinator reviews, commits and keeps the kickoff current (`start-milestone` section 5).

| | |
|---|---|
| Status | Approved by the coordinator after plan review (CH-062) |
| Milestone | M1 - Tier 1 end to end (spec 16 section 4), phase P2 of `docs/plans/2026-11-29-m1-phases.md` |
| Written | 2026-12-10 |
| Requirement IDs | 181: the P2 rows of the phase map, section 4 (177 untested at the start; DAT-101, DAT-104, ING-122 and ING-142 already have tests, which this plan keeps or extends); plus the M1 parts of M0- and P1-placed requirements the phase map gives P2 (section "Carry-forward") |
| Phase exit | Section "Completion checks" below; the phase map's section 1 rules |

**A user can** (M1, spec 16 section 4): install the plugin or CLI, create a corpus, ingest
folders and files of the base formats, search with hybrid retrieval at T1, open and verify
citations, subscribe to corpora, export, import, snapshot and restore, approve gated actions
at a terminal, read `status` and `doctor`, give feedback, and run a golden-query comparison
against the two baselines. **After P2 alone** a developer can declare folder and file roots
for a corpus, run an `ingest` or `sync` job (or a dry run) from Python, and get every base
format turned into versions, masked extracted text, chunks with locators, tables with
summaries, keyword rows, durable re-embed marks and, while `index.dense` is on, one bounded
`embed` job per space written at the end of a run; list
and remove documents; and ask whether a corpus looks stale. No tool exists yet (P6), no
embedder runs (P3, P4), the `embed` job that consumes the marks is P4's, and `corpus_create`
is P3's.

**Goal:** Build spec 03 for M1 (the nine steps, roots and identity, ignore rules, sync and
dry run, acquisition and origin records, the secret scan applied, every base-format parser,
tables, metadata, structure and code chunking, the hand-off to indexing, updates, the job and
its run report, `staleness_check`, `document_list` and `document_remove`), the parts of spec 15
it calls (injection check, secret scan and mask, `mask_text`, `redact`, parser and git
hardening), the sizing tokenizer (MOD-075) and `retrellys secrets test` (PLG-269).

**Architecture:** `ingest/` grows from P1's commit and propagation into the pipeline: one
module per step (`roots`, `ignore`, `discover`, `sync`, `acquire`, `origin`, `document`,
`handoff`, `metadata`, `chunker`, `codechunk`, `tables`), a parser registry with one module
per format under `ingest/parsers/`, and the job handler (`ingest/job.py`) the worker runs for
the kinds `ingest` and `sync`. Parsers run in child processes started with a scrubbed
environment (`ingest/parse_pool.py`) and send their result back as JSON, so a hostile file
can crash or hang only its child. `security/` holds the rules ingestion calls: the secret scan
and mask, the injection check, redaction, and the subprocess, git and archive guards. The
sizing tokenizer is `models/sizing.py`, the first module of spec 09's package. Every write
still goes through P1's `commit_version`, `reprocess_version` and `remove_source` inside one
fenced transaction per document; `ingest` imports `storage`, `security`, `models` and `tiers`,
never the reverse.

**Tech Stack:** as P1, plus the parser packages of spec 03 section 8.3, `tokenizers`
(MOD-075) and `dateparser` (spec 03 section 10.1), after their review (Task 2).

**Spec:** spec 03 (whole file, M1 parts); spec 15 sections 4 to 6 and SEC-322; spec 01
sections 2.1, 3, 4, 5, 6, 7.1 to 7.4, 8.1 (`table_summary`), 15 (DAT-257); master sections 5,
9 (MST-124 to MST-127), 3.3, MST-007, MST-066, MST-202; spec 09 MOD-075; spec 11 PLG-269;
spec 02 STO-348, the tables P2 writes (section 5, with Ingestion records and Re-embed marks)
and STO-160 to STO-168; spec 04 sections 2.4, 2.5 and 5.3 (the hand-off, the re-embed marks
and the write step of an `embed` job; TIR-007, TIR-025, TIR-026, TIR-061, TIR-063); spec 13
section 4 (the consent procedure P2 reaches through a seam; CH-055); spec 12 section 5.3 (the
`ingest` keys). Read the decision log (D-001 to D-123) before any task: D-006, D-016, D-017,
D-030, D-037, D-045, D-075 to D-077, D-092, D-101, D-104, D-106, D-108 and D-114 to D-123
bind this phase most. The specs win over this plan; a difference is a plan fix.

## Global Constraints

All of M0's and P1's global constraints hold (`docs/plans/2026-11-20-m0-foundation.md`,
`docs/plans/2026-11-29-m1-p1-storage-core.md`): uv-managed Python 3.12 and 3.13; SHA-256
lowercase hex; UTC timestamps `YYYY-MM-DDTHH:MM:SS.sssZ`; the error contract of MST-100; test
names `test_<what>__<ID>[__<ID>]`; repositories take the caller's transaction and never open
one; a write that changes a visible table raises the epoch in its transaction; no document
text, query text or secret in a log line; nothing in `src/` downloads, installs, `exec`s or
`eval`s code. In addition:

| Constraint | Detail |
|---|---|
| Test first, red run quoted | Each task's report quotes the failing run before the code. A test of existing P1 code is shown red on the code before the change in a scratch worktree (`git worktree add --detach <dir> HEAD`), never with `git stash`. A guard's test fails when that guard alone is removed; a red run that fails only with `TypeError` or `AttributeError` on a new signature does not count (`.claude/rules/testing.md`) |
| Suites | Before wave 1 dispatches, the coordinator commits `tests/security`, `tests/models` and `tests/ingest/parsers` in `SUITE_TABLE` of `tests/conftest.py` as `pipeline` (with `tests/ingest`, already `pipeline`), with an empty `__init__.py` in each, so no task of wave 1 depends on another for collection. Each task names the suites its inner loop runs (`uv run pytest --suite <name>`): `pipeline` for `tests/ingest`, `tests/security` and `tests/models`, a storage suite only where it changes `tests/storage`; and runs the full suite on Python 3.13 before hand-back (D-112) |
| Markers and budget | A test that starts a parser child, a `git` process, a child Python or a worker is marked `slow` whatever its local time; one that holds the worker lease or runs the worker loop is also `process`; a wall-clock bound under 1 s is `serial`; a test that scans megabytes is `slow` (RDM-224). Lease and worker timings come from `tests/support/timing.py` (`HEARTBEAT_S`, `LAPSE_S`, `ELECTION_POLL_S`, `IDLE_EXIT_S`); a new value is named there with its reason. Child processes are stopped tree and all with `tests/support/procs.py` (`stop`), a lease holder suspended only through `suspend_outside_writes`, and a kill at a named state goes through `worker_entry --exit-after-unit` (Task 29), measured from that event. A resume test that needs no second process uses the in-process pattern of `tests/storage/test_jobs.py`: the units commit under one `LeaseToken` generation, `requeue_orphaned` with a higher one stands in for the next holder's acquire, and the test starts no child and waits on no timing key. Each kill-and-resume test names its method in "Kill and resume tests" below |
| Transactions | No write transaction spans a parse, scan, hash, file copy, tree walk or `git` call (STO-051, choice 14) |
| Per-document errors | One bad document never stops a run (D-037, choice 15) |
| Test IDs | Every test named in a task carries the requirement ID it verifies (CLAUDE.md rule 3); a test that checks a plan-level rule names the requirement whose clause it serves |
| No model, no network | Tests never download a model or a grammar and never open a network connection. The sizing tokenizer's file is a fixture `tokenizer.json` the test writes; `pick_embedder`, `estimate` and `request_consent` are fakes behind the protocols of Task 29 (`tests/support/ingest_fakes.py`) |
| No foreign text in fixtures | Fixture documents are written by the tests or by builders in `tests/support/` (`pdf_builder.py`, `msg_builder.py`, `office_builder.py`): no copied document, no personal name, address or path. Secret fixtures use values built at test time from documented example shapes (for example the AWS example key), never a live-looking credential committed as one string, so GitHub's push protection and the publishable scan stay quiet |
| Parsers wrap their library | Each parser module imports its third-party library and returns only `ParseResult` (MST-041); nothing outside `ingest/parsers/` and `models/sizing.py` imports a parser or tokenizer package. A test lists the imports (Task 15) |
| Hostile input | Every parser task has a test feeding a malformed file of its format: the result is a parse failure of that document, never an exception that escapes the child or a hang |
| Shared tree | Tasks of one wave touch disjoint files (section "File ownership"). Never `git stash`, `git checkout -- <path>`, `git reset` or `git clean`. The coordinator commits each task by path |
| Platforms | Every test runs on Windows, macOS and Linux in CI; platform differences (case folding, symbolic links and junctions, extended attributes and alternate data streams, process trees, `git` on `PATH`) are branches inside one test, never a skip under `tests/cli`, `tests/api/conformance` or `tests/support` (RDM-102) |
| Privacy | No personal names, email addresses or local user paths in committed files (RDM-226) |

## Review Focus

Inputs the specs imply and no single requirement names. Each has a test in the owning task.

1. **A file that changes, vanishes or turns into a directory while a sync reads it** (ING-063):
   the document is re-queued once, then fails `ING_FILE_UNSTABLE`; the run goes on; no partial
   version, chunk or original. Task 26 (stat before and after the read) and Task 29 (the
   re-queue).
2. **Names that differ only in case or Unicode form under one root** (D-077, ING-019): a
   decomposed `é` and a composed one, `Readme.md` and `README.md`, on a folding and an exact
   root, on each system. Task 12, and Task 34's fixture corpus moved between roots.
3. **A parser that hangs, crashes, or answers with a malformed or oversized JSON result**
   (ING-103): the document fails with its code, the pool replaces the child, the next document
   parses, and no child outlives the job or a killed worker (Windows: the launcher's whole
   process tree and the job object). Task 16.
4. **A secret that spans a block boundary or sits in a table cell, title or date `raw_text`**
   (ING-090, SEC-071): masked in every stored string, offsets unchanged. Task 27, on fixtures of
   Tasks 18 to 21.
5. **An empty file, a file of only whitespace, and a file with a byte-order mark and `\r\n`
   endings** (ING-104, DAT-101, DAT-104, DAT-126): line numbers equal the file's, `line_count`
   by DAT-104's rule, no chunk with empty text except a figure chunk. Tasks 15 and 24.

## Owner points

Settled by the owner before this plan, and the points this plan raises.

| Point | State |
|---|---|
| `lxml` with its bundled libiconv | Accepted (D-108). Task 5 writes its register entry and NOTICE entry |
| Licences outside SEC-301's allow-list (Task 2's "Needs the owner" list) | **Decided by the owner:** `CNRI-Python` joins the allow-list for `regex` (D-115); the native libraries bundled by `pypdfium2` and `Pillow` are accepted with a NOTICE entry per component, and `pypdfium2` gets a reviewed licence override in `policy.toml` (D-116). SEC-301 says so (CH-052), and that the override holds only while the locked version equals the one it names, a new override needing an owner decision (CH-054); Task 5 carries them out |
| Task 2's "Needs the owner" items 4 and 5 | Item 4 (the lock cutoff) is Task 5's first step: the cutoff on or after 2026-11-30 so `lxml` 6.2.1 is eligible. Item 5 (the Hub client stack in the base install) is settled by MOD-252, which puts `tokenizers` in the base install; its `huggingface-hub` dependency stays unimported (Task 5's scan) |
| A bundled component under a copyleft licence found by Task 5 (a GCC runtime in a `pypdfium2` wheel, Task 2's report section 10.1, or an unread component) | **Decided by the owner:** the GCC runtime bundled by `pypdfium2`'s musllinux wheels is accepted with register and NOTICE entries (D-117); `hf-xet` stays, with its MPL-2.0 crates `colored` and `option-ext` named in NOTICE (D-119, superseding D-118). Any other copyleft component still goes to the owner before the lock is committed |
| How the re-embed list survives and is consumed (spec review of specs 02 to 16, M1) | **Decided by the owner: durable re-embed marks** (owner, 2026-12-11, replacing the held re-embed jobs of 2026-12-10): `index_changes` writes a `reembed_marks` row per space in the document transaction, and the end of the run runs spec 04 section 5.3's write step, which writes one bounded `embed` job per space when none is present (choice 1; CH-054, CH-056) |
| Approval kind `consent` for a `cpu-heavy` job above `budgets.consent.cpu_heavy_ask_minutes` | **Decided by the owner: in M1, built in P3** with pending approvals and `retrellys approve` (CH-055). P2 reaches it only through the `ConsentGate` seam (choice 6), faked in P2's tests |
| A `cpu-heavy` `ingest` or `sync` run over `budgets.consent.cpu_heavy_ask_minutes` | Asks before its job is written, decided by the coordinator within D-092 (ING-290, OPS-020; CH-058); the owner is told |
| ING-352: 25 `[CAL]` consecutive `ING_DOCUMENT_FAILED` documents fail the job | **Confirmed by the owner**; the spec states what the failure leaves (choice 15, CH-050, CH-054) |
| Three P2 call points that use P3 functions (ING-006's `pick_embedder`, ING-290's first-run estimate, and the end-of-run `embed` job's estimate and consent, ING-251) | This plan builds them against protocols with fakes and P3 binds the real functions, so P2 waits on no P3 task (choice 6; CH-046). The phase map states it: section 2, P2's entry, P3's "From P2", and section 5.1's ING-251 row placed in P3 (CH-056). The owner is told |
| SEC-043's prompt builders (`prefix`, `extract`, `summarize`, work items, answer synthesis, the judge) arrive in M4 and later | Spec 16 marks SEC-043 `parts`: the `llm_excluded` function and its count are M1, each prompt builder's call arrives with the builder (Task 1; RDM-201: no sentence under "A user can" changes). The owner is told |
| The byte form of the processing fingerprint (MST-126) | **Decided by the owner: D-114** (choice 9) |
| The spec clarifications of choices 1 to 3 and 11 to 17 and of the plan reviews (`docs/plans/reviews/m1-p2-plan-review.md`, `m1-p2-plan-rereview.md`) | Made in planning by Task 1 under the kickoff's authority (clarifications inside approved requirements; spec 04 open point 13 and spec 02 open point 19 were given to P2 planning), each reviewed by the `spec-reviewer` (`docs/specs/reviews/03-01-p2-planning-clarifications.md`, `02-04-12-13-15-16-p2-planning-clarifications.md`, `p2-planning-review-fixes-recheck.md`) and their findings fixed (CH-050 to CH-054); a file stays `approved` when its review leaves no must-fix (`.claude/rules/specs.md`). The owner is told, including that DAT-031 no longer counts a platform with no birth time as a failed lookup (CH-048) |

## Choices this plan makes

Implementation choices within the specs and decisions. Those that settle an open point or
word a spec sentence were written into the specs by Task 1 and Task 3 in the planning session,
reviewed by the `spec-reviewer`, and recorded in `docs/changes.md`; choice 9 is the owner's
decision D-114.

| # | Choice | Reason |
|---|---|---|
| 1 | **The re-embed list is durable marks; the end of the run runs the write step, which writes one bounded `embed` job per space** (ING-251, ING-031, TIR-025, TIR-026, TIR-061, TIR-063; spec 02 section 5, Re-embed marks; spec 04 section 5.3, Bounded jobs and The write step; owner, 2026-12-11; CH-054, CH-056, CH-057). **Marks.** For each `changed` chunk that is indexed, while `index.dense` is on, `index_changes` calls `VectorIndex.mark_reembed(txn, ids)` inside the document's transaction, which writes one `reembed_marks` row (`mark_seq` INTEGER `AUTOINCREMENT`, `model_fingerprint`, `chunk_seq`, `marked_at`; unique (`model_fingerprint`, `chunk_seq`)) for each space of the corpus whatever its `state` (a `retired` one included, so a rollback finds its stale vectors marked; in M1 a corpus has only its `active` space), with `INSERT ... SELECT ... WHERE NOT EXISTS`, never an upsert or `REPLACE`, so a chunk marked twice keeps one row, its `mark_seq` and its first `marked_at`; with no space nothing is written (the chunk then wants a vector, STO-105). The mark commits with the document or not at all. `add` and `copy_vector` delete a mark in their transaction (a refused vector included, STO-109), unindexing (the orphan of a chunk that stops being indexed) deletes a chunk's marks in every space (STO-103) while the dense-off orphan keeps them (spec 02 section 5's deletion list names only unindexing), deleting a space deletes its marks (STO-107), and `unmark` deletes the named ids of a space (Task 36; `abort_build`, which also deletes them, arrives in M3). `marked` and `count_marked` take a `max_mark_seq` limit (null: none), `max_mark_seq()` returns the highest number ever given (0 when none), and `coverage` returns the marked count (STO-105). `IndexDelta.reembed` still lists the chunks; a delta whose only reason is `reembed` names no `embed` (TIR-026). **Per document**, the job uses `delta.jobs` only for eager jobs after the commit (ING-251 (3)); it never enqueues `embed` per document. **The write step at the end of the run** (Task 30, `ingest/embed_write.py`; spec 04 section 5.3; CH-056, CH-057) runs only while `index.dense` is on, after the last record checkpoint of a run that ends `succeeded` (an unchanged sync included, ING-031), for each space whose `state` is `active` or `building` (in M1 the `active` one): (1) **read**: if an `embed` job of the space (parameter `fingerprint`) is `queued`, or `paused` with no `cancel` pending, it is present and nothing is written (a `running` one does not count, since its bound takes no newer work); otherwise read, in one read transaction, the `bound` (`chunk_seq`: `ChunkRepo.max_chunk_seq()`; `artifact_seq`: `corpus_meta.artifact_seq_high`; `mark_seq`: `max_mark_seq()`) and its `count`, the distinct index ids within those three limits, not held out by the caller's `skip` (pairs of an id and the `max_mark_seq()` read at its refusal; held out while no newer mark exists, CH-058), that want a vector or are marked in the space, each id once (`VectorIndex.count_wanting_or_marked`, one SQL count that reads no `vector`); with a count of 0, nothing is written; fix the new job's `job_id`; (2) **estimate** the count through `IngestEstimator.embed_run` (the space's stored time per chunk, MOD-064, or MOD-066's estimate with its `basis`; P3 binds it): `free` when the estimate is at most 5 minutes `[CAL]`, otherwise `cpu-heavy` (TIR-061); (3) **consent**, for `cpu-heavy` only: `ConsentGate.request` outside any transaction, naming the `job_id`, with `origin = ingestion_handoff` and `mode = eager` (TIR-007's table); a job handler has no elicitation channel, so the bound gate answers `approved_told` or `pending` (spec 13 section 4, step 7); on `refused` nothing is written and the work waits; (4) **write**, in one fenced transaction: re-check (1)'s presence (`JobQueue.find_present_in`) and write the job through `enqueue_in` with parameters `fingerprint`, `bound` (`{chunk_seq, artifact_seq, mark_seq, count}`) and `skip`, the class, the estimate, TIR-028's priority and the `job_id`; `free`, `approved_told` and `approved` give a `queued` job, with the answer's `consent_ref` when it has one, and `approved_told` adds `TIR_EMBED_QUEUED` with the estimate, its `basis` and the `pause` hint to the run report; `pending` gives a job written with `needs_consent`, `wait_for = 'cost'` and the `approval_id` (so `paused` with `consent`), and the run report carries `OPS_APPROVAL_PENDING` with the `approval_id` and the estimate (STO-160's consent fields); (5) **present after all**: when (4)'s re-check finds a job it writes none, and after the transaction a `pending` request is ended `failed` with `job_gone` through `ConsentGate.job_gone` (STO-032, OPS-089); if that call fails, the request stays pending and acting on it later ends it the same way; a repeat after a crash asks again beside it; (6) **decided in between**: after (4) commits a `pending` job, `ConsentGate.after_write(job_id, approval_id)` reads the request once more, outside any transaction: denied, it cancels the job (`settle_consent` with `denied`, D-058); no longer `pending` for another reason, it clears the job's `approval_id` (`settle_consent` with `cleared`), so `resume` asks again; P3 binds both, and P2 reaches them only through the seam (CH-057). A run resumed after a crash repeats the step and writes no second job while the first is `queued` or `paused` (with `data.worker.max_running_jobs` above 1 a second bounded job is possible and safe). The step run at the end of an ingestion run passes an empty `skip`; only an `embed` job passes one (P4). A run that ends `failed` or `cancelled` writes no job; its marks wait for the next run's write step, and so do the marks a cancelled or failed `embed` job leaves; a restore or an import writes none. The other triggers of the write step (`index.dense` turned on, TIR-028; an `embed` job's empty selection; the end of a `prefix` job, M4) are not P2's and call the same function. The `embed` job that consumes the marks within its bound (spec 04 section 5.3 steps 1 and 5) is P4's. **With `index.dense` off**, `index_changes` marks nothing and orphans the vectors of every `changed` indexed chunk in every space (STO-103, TIR-025), and the end of the run writes no `embed` job | No window remains between the commit and the record of a stale vector; no job parameter grows with a large reprocess; a cancelled job loses nothing; a job does only the work its class, estimate and consent covered (OPS-032); no re-embed runs without the notice or consent D-092 requires; a vector known to be stale is never served after dense comes back |
| 2 | **Skip and failure records.** `dead_letters` gains `content_sha256` and `processing_fingerprint` (nullable; written for a document failure, ING-046). The corpus table `ingest_skips` (`canonical_uri` primary key, `reason`, `content_sha256`, `processing_fingerprint`, `scan_mode`, `recorded_at`) records ING-093's skip; a sync consults it only while `ingest.secrets.mode` is `skip` and the hash and processing fingerprint match (so a changed scan setting scans again, CH-068), and any other outcome for the URI deletes it. The `corpus_meta` row `last_expiry_pass` holds ING-274's time. The table and columns are amended into `0002_m1.sql` (STO-251); the row appears at the first full pass; export and snapshot copies empty `dead_letters` and `ingest_skips` (OPS-103); all stated in spec 02 section 5 | The specs require the records and named no storage. A skip is not a failure, so it stays out of `document_list`'s `failed` view |
| 3 | **Document states (ING-002) are checkpoint units.** The job's work list is stored in units `plan:<k>`, 1,000 items `[CAL]` each, in `job_checkpoints.detail_json` (STO-162 now stores a unit's detail), so a resumed job does not rediscover. Each document `n` has the unit keys `doc:<n>:acquired` (detail: `content_sha256`, `source_mtime_ns`, the temporary copy's name), `doc:<n>:indexed` (the document commit is this checkpoint's `apply`, with `exempt="document"` and the epoch raised there; it writes `ingest_state = 'indexed'`) and `doc:<n>:failed`. `recorded` is step 9: the record checkpoint `record:<b>` of each batch (choice 12) writes `ingest_state = 'recorded'` and the batch's report counts for its documents and raises the epoch once for the batch, apart from the one raise of each document commit (ING-297). A resumed job re-stats each document with no `acquired` unit: a vanished file is skipped `vanished` (the next sync removes it), a changed one is acquired with its new bytes; an `acquired` document whose temporary copy is gone or whose re-read hash differs is acquired again once; an `indexed` one not yet recorded joins the next batch, with no span for the stages an earlier process ran (ING-295) | Every state lives in one durable place (STO-162) and each write is one transaction; a document commit never runs twice |
| 4 | **Parsers run in a pool of `subprocess` children** (`ingest/parse_pool.py`), not `multiprocessing`: each child is `python -I -m retrellysrag.ingest.parse_child` (isolated mode: no working directory or `PYTHON*` variables on its import path), started with `security.subproc.scrubbed_env()` (SEC-090), its working directory a private empty directory under the corpus's temporary directory, and on Windows `CREATE_NO_WINDOW` in a job object with kill-on-close. A request is one length-prefixed JSON object on stdin (format id, options, the path of the acquired temporary copy); the answer is one length-prefixed JSON `ParseResult` on stdout, at most 64 MiB `[CAL]` (a larger one is `ING_PARSE_FAILED`, cause `answer_too_large`), decoded one at a time and shape-checked in the parent, since decoding takes about 25 times the answer's size (CH-101). A timeout kills the child's tree (`security.subproc.kill_tree`) and starts a new one. The child has its own watchdog (it exits `parse_timeout_s` plus 10 s `[CAL]` into a request; on POSIX a per-request `SIGALRM` timer at its default action fires 2 s `[CAL]` after that bound, so a parse that holds the GIL cannot stop it; the alarm ends the child alone, and processes such a parse started may outlive it) and exits when its stdin closes, so it outlives a killed worker by at most the watchdog bound, plus 2 s while a parse holds the GIL (CH-105); on POSIX each child leads its own process group, which every exit path kills (CH-101); its memory is limited to 2 GiB `[CAL]` (`RLIMIT_AS` on Linux, the job object's limit on Windows; macOS enforces no limit, a known gap stated in Task 16's report). Test parsers reach the child only through a constructor argument the production parent never passes (`_test_parser_files`): the pool then runs that test file as the child's script, which calls the production loop with its fake parsers, since SEC-305's scan forbids `spec_from_file_location` in `src/` (CH-096). `parse_pool.py` and `security/gitcmd.py` are the two entries added to the MST-020 scan's `ALLOWED_LAUNCHES` | `multiprocessing` children inherit the parent's environment, which SEC-090 forbids; JSON (not pickle) keeps a compromised child from running code in the parent; a path instead of base64 bytes keeps four workers within 16 GB |
| 5 | **Parser fixtures are built, not committed**: `tests/support/pdf_builder.py` writes minimal PDFs by hand (pages, text runs with font sizes, an outline, Info and XMP, an image object), `office_builder.py` writes `.docx`, `.pptx` and `.xlsx` through the parser libraries plus raw XML parts for hidden runs, and `msg_builder.py` writes a minimal compound-file `.msg`. EPUB, email, notebooks and the text formats are written as bytes in the tests | Deterministic, licence-clean fixtures with no binary files in the tree |
| 6 | **The P3 call points are protocols** in `ingest/services.py` (Task 29), with fakes in `tests/support/ingest_fakes.py`. `EmbedderPicker.pick(corpus_uid, *, bytes_total, chunks_expected) -> PickResult | None` (ING-006); `IngestEstimator.first_run(*, bytes_to_read, chunks_expected) -> Estimate | None` (ING-290, used by the start operations, Task 31) and `IngestEstimator.embed_run(fingerprint, *, chunks) -> Estimate` (the space's stored time per chunk, MOD-064, through MOD-066's `estimate`, or MOD-066's estimate with its `basis` when no timing is stored; TIR-061); `ConsentGate.request(ConsentRequest) -> ConsentOutcome` (spec 13 section 4's `request_consent`, called outside any transaction with the `job_id` the caller fixed; it records any approval and writes no job, answering `approved`, `approved_told`, `pending` with an `approval_id`, or `refused`; TIR-007) `ConsentGate.job_gone(approval_id)` (a pending request whose job was not written ends `failed` with `job_gone`; STO-032, OPS-089) and `ConsentGate.after_write(job_id, approval_id)` (write step 6: a request decided between the consent call and the write settles the job through STO-160's `settle_consent`, CH-057). `ingest/services.py` also holds the one new-job write both callers use: `consent_enqueue_args(outcome)` maps an answer to `enqueue_in`'s arguments (`queued` with any `consent_ref`; `needs_consent`, `wait_for = 'cost'` and the `approval_id` for `pending`) and its notice, so the write step (Task 30) and the start operations (Task 31, choice 18) write a job after consent the same way. The job takes them through `IngestServices`. P2 tests ING-006's call order, ING-290's class and consent, and the end-of-run job's class, write and notice against the fakes; P3 binds `pick_embedder`, `estimate`, `request_consent` (the `cpu-heavy` case of kind `consent`, CH-055), the `job_gone` ending and `after_write` (over `settle_consent`, CH-057) and adds the tests that carry MOD-070, MOD-064, MOD-066 and OPS-089 with ingestion (section "Carry-forward"; phase map section 5.1) | P2 waits on no P3 task (phase map, P2 Entry) |
| 7 | **The format table is written once.** `ingest/formats.py` (Task 15) holds every `format_id` of ING-117 with its extensions, sniff rule, capabilities and the module path of its parser, imported lazily in the child; the registry and discovery read it. Each parser task adds only its own module; a format whose module is absent is `unsupported_format` until its task lands | Parser tasks of one wave touch disjoint files |
| 8 | **One emit path for chunks.** `ingest/drafts.py` (Task 35) holds `ChunkDraft`, `ChunkSettings`, `ChunkPlan` and the packing helpers; `ingest/sentences.py` the sentence splitter. The code chunker (Task 22), the table packer (Task 23) and the structure chunker (Task 24) all build on them | Every chunk gets the same identity rule (MST-062, D-106), and the three chunkers no longer wait on each other |
| 9 | **The processing fingerprint is D-114's**: the full lowercase hex SHA-256 of `["processing", parser_name, parser_version, toggles, options, chunker_version, sizing_tokenizer, secret_rules_fingerprint, injection_rules_version]`, `options` being the settings of spec 03 section 4's `options` table that apply to the version's format, each in the JSON type the table gives it (a float key written with `.0` when whole), every key present at its default while it is not yet registered (CH-054). `ingest/fingerprint.py` (Task 37, wave 5, so sync and the document commit both use the real encoder) holds the table as a tuple of (key, JSON type, applies to), and a test compares it with spec 03's table and checks spec 03's golden vectors | Owner decision D-114 |
| 10 | **`git` runs only through `security/gitcmd.py`**: only ING-081's read-only commands (`config` only with `--get`), with the fixed arguments of SEC-093 (`-c core.fsmonitor=false`, `-c core.hooksPath=<an empty directory under the data home's cache>`, `-c log.showSignature=false`, `-c protocol.allow=never`, `-c protocol.<name>.allow=never` for `file`, `git`, `ssh`, `http`, `https`, `ftp`, `ftps` and `ext`, `--no-pager`; CH-054, CH-056) plus `--no-optional-locks`, the scrubbed environment plus `GIT_TERMINAL_PROMPT=0`, `GIT_NO_LAZY_FETCH=1` and the home variables git needs to read its global configuration (SEC-093, CH-047), and a tree kill on its timeout. One pure function, `build_git_call`, makes the argument list and environment `run_git` passes to `subprocess`, so each fixed argument has a test that fails when it alone is removed. In M1 only `ls-files` and `config --get` (`--get` plus at most `--null`, `--type=<t>` or `--path`, and one name) run; `rev-parse`, `log`, `status` and `describe` are refused before a process starts until M7 (SEC-093, CH-051) | In M1 only ING-015 calls `git`; git roots (M7) build on this module |
| 11 | **The daily expiry pass is a job** of kind `expiry_pass` (`ingest/expiry.py`): DAT-076 over every source, `last_expiry_pass` set, its successor enqueued with `not_before` one day `[CAL]` later. `register_expiry_hook` adds an `on_acquire` hook to the worker lease that enqueues it when the last pass is more than a day old and none is queued; an `STO_DB_BUSY` inside the hook is logged at warning and skipped (the next acquire or run end enqueues it), any other error follows P1's hook rule. A job whose `not_before` is in the future is not claimable, so it keeps no worker from its idle exit (STO-191). A run's record step evaluates expiry for every source the run visited, unchanged ones included, and runs the full pass when due (ING-274, CH-044) | No new thread or timer; `storage` imports nothing from `ingest` |
| 12 | **Stage events** (ING-295, MST-110): a batch is the documents of one record checkpoint `record:<b>` (50 `[CAL]` documents). Its per-document stage spans (start and end of each of the nine stages) are written in that checkpoint's detail (STO-162); a stage that ran in an earlier process (before a crash and resume) has no span and is left out of the spans and aggregates. At the end the job reads the `record:` details (`unit_details`, STO-162), builds the final run report (STO-168) from them, with per-batch aggregates for every batch (count, total and maximum per stage) and the per-document spans of the last 20 `[CAL]` batches, and passes it to `finish`, whose transaction deletes the checkpoints of a `succeeded` job; also logged at debug (CH-050, CH-054) | The run report is the job's durable record (MST-093) and stays bounded on a large run; spec 14's `query_stage` rows are for queries |
| 13 | **Three error codes join ING-352**: `ING_FILE_UNREADABLE` (retryable), `ING_SCAN_FAILED`, `ING_DOCUMENT_FAILED` (CH-044) | ING-292, ING-094 and D-037 dead-letter these cases with a code |
| 14 | **No write transaction spans file or parse work** (STO-051). `discover` takes no transaction (a new root's case rule is probed first and recorded in one short write); `classify` reads a ledger view in one read transaction and hashes outside it; steps 3 to 7 (`prepare_document`) run in memory and the document's write opens only for the commit (`commit_document`, the `indexed` checkpoint's `apply`) | ING-003 is about what commits together, not how long a transaction stays open |
| 15 | **A per-document error never stops the run** (D-037). Inside a document's steps, any exception other than the storage classes (`STO_DB_BUSY`, `STO_DISK_FULL`, `STO_DB_CORRUPT`, `LeaseLost`) fails that document with its code (`ING_DOCUMENT_FAILED` when no other fits), logs the exception's type at error with no text, and the run goes on; 25 `[CAL]` consecutive `ING_DOCUMENT_FAILED` documents fail the job with that code and a hint naming `retry_failed` (ING-352): committed documents stay committed, the re-embed marks they wrote wait for the next `embed` job, and a new `sync` (a new job, which reads none of the failed job's checkpoints) finds the committed documents `unchanged` by hash, processes the ones the failed run did not reach and skips the streak's documents `previously_failed` unless `retry_failed` is set (ING-046) | A bug or a hostile document fails one document; a systematic bug still stops the job quickly |
| 16 | **Removal is a job.** `document_remove` returns a job of kind `document_remove` (handler in `ingest/job.py`, Task 29) with one unit per selected source; Task 31 creates it | Spec 03 section 18 returns a `job_id` for propagation |
| 17 | **Originals wait for the scan, and the file copy runs before the write transaction.** Acquisition hashes while writing a temporary copy (mode `0600` on POSIX, through `private_dir` and `private_file`, SEC-220) in the corpus's temporary directory. Once the scan has passed and the mode is not `skip`, `prepare_document` places the copy under its content-addressed name (`store_original`, which calls `OriginalsStore.put` from the copy, not the source, so ING-060's single read of the source holds) and deletes the copy; then `commit_document`'s transaction records it (`OriginalsStore.record` with the `PutResult` that `store_original` returns: the `originals` row and `original_state = 'stored'`). `store_original` returns `None` for a failed copy, and the version is committed `not_stored` with a warning (DAT-054). When `record` raises `FileNotFoundError` (the object was moved aside by `collect_unreferenced` between the `put` and the commit, possible only with `data.worker.max_running_jobs` above 1), the commit's transaction rolls back and the document is committed once more with `original_state = 'not_stored'` and a warning in the run report (DAT-054); it is not a document failure and does not count towards ING-352's streak. STO-051 forbids a file copy inside a write transaction; STO-061 ("files outside the database are written before the transaction that references them; a crash leaves at worst an unreferenced file, which collection removes"), STO-140 (the row is written in the document transaction after the object exists) and ING-060 (the copy is moved to its content-addressed name after the scan and before the version becomes `current`) allow this order. A failure or crash between the `put` and the commit leaves an unreferenced object, which `collect_unreferenced` (STO-282) removes; a crash before the `put` leaves a temporary file, which STO-279 sweeps. In `skip` mode the copy is deleted from `tmp/` (ING-093) | SEC-074: `skip` stores no original; no write transaction spans a file copy |
| 18 | **The start estimate and consent of ING-290** are computed by the start operations (Task 31) before the job is written (D-092; CH-058). **Estimate.** A stat-only `discover` of the named roots (no read, no hash, no transaction) gives the bytes to read (every file on a first run; on a later one, the files whose size or `mtime_ns` differ from the ledger). The walk has a time budget of 2 s `[CAL]`, checked between directories; past it the walk stops and the estimate uses what it has and says so (`partial: true` in the result): on a later run it scales the bytes seen by the ledger's file count over the files seen; on a first run the bytes seen give a lower bound, stated as such, and the job is `cpu-heavy` (a walk longer than the budget means more files than a 5-minute run covers `[CAL]`). A corpus with a previous run report uses that run's bytes per second (`previous_rate`, Task 28; ING-032), otherwise `IngestEstimator.first_run` with `chunks_expected` = bytes to read divided by 4 × `ingest.chunk.target_tokens`, rounded up `[CAL]`. Over 5 minutes `[CAL]` the job is `cpu-heavy` and the result states the estimate; `defer` starts it `paused` with `deferred`. **Consent** (ING-290's clause; spec 13 section 4, step 7, a new job; CH-058). A `cpu-heavy` start fixes the `job_id` (STO-160), calls `ConsentGate.request` outside any transaction (`operation` the job kind, the estimate, `origin = user_call`, or `system` when the plugin starts the run, `mode = one_off`; OPS-020), then writes the job in one transaction through `enqueue_in` with `consent_enqueue_args` (choice 6): `approved_told` (an estimate within `budgets.consent.cpu_heavy_ask_minutes`) or an elicited `approved` gives a `queued` job, or `paused` with `deferred` when the caller asked for that, carrying the answer's `consent_ref` when it has one (an `approved_told` answer has none, CH-059); `pending` gives a job `paused` with `needs_consent`, `wait_for = 'cost'` and the `approval_id`, and the result carries `OPS_APPROVAL_PENDING`; then `after_write` (choice 6) settles a request decided in between, as the write step's step 6 does; `refused` writes no job and returns `OPS_CONSENT_DECLINED`. The job ID is returned whenever a job is written; the call waits for no work (MST-035). With no gate bound (before P3), a `cpu-heavy` start is written `paused` with `deferred` and a notice, so no long run starts unasked. A `free` start asks nothing | ING-290 needs the class before the job exists; discovery is the one input that costs no read; the budget keeps the start within MST-035's "returns at once"; D-092 and master 6.3 make a long `cpu-heavy` job ask first |

## New dependencies

Every package below is added by Task 5 only after Task 2 has read its release history and
licence (SEC-302) and the owner has answered any point Task 2 raises.

| Package | Licence (to confirm) | For | Note |
|---|---|---|---|
| `pypdfium2` | BSD-3-Clause or Apache-2.0 (no SPDX field: reviewed override, D-116); bundles PDFium and its third-party libraries | PDF text layer | Bundled components and their licences in Task 2's report, section 10; NOTICE entries (D-116) |
| `pypdf` | BSD-3-Clause | PDF XMP metadata | |
| `python-docx`, `python-pptx`, `openpyxl` | MIT | Office | `python-pptx` brings `XlsxWriter` and `Pillow` (MIT-CMU; bundled native libraries accepted, D-116); `openpyxl` brings `et-xmlfile` |
| `beautifulsoup4` | MIT | HTML, EPUB | brings `soupsieve` |
| `lxml` | BSD-3-Clause, bundles libiconv (LGPL-2.1) | HTML, EPUB, XML, Office | D-108; register and NOTICE entries (SEC-301, M1 part) |
| `markdown-it-py`, `python-frontmatter` | MIT | Markdown | bring `mdurl`, `PyYAML` |
| `striprtf` | BSD-3-Clause | RTF | |
| `python-oxmsg` | MIT | `.msg` | brings `olefile` |
| `nbformat` | BSD-3-Clause | Jupyter | brings `fastjsonschema`, `jsonschema`, `referencing`, `rpds-py` (native), `jupyter-core`, `traitlets`, `platformdirs` (and `pywin32` on Windows, PSF-2.0) |
| `ruamel.yaml` | MIT | YAML | `ruamel.yaml.clib` is an optional extra of it and is not installed |
| `tree-sitter` and the grammar wheels of spec 03 section 12 | MIT | code | Task 2 checks each grammar wheel for Windows, macOS arm64 and Linux on 3.12 and 3.13 (spec 03 section 12, CH-066) |
| `charset-normalizer` | MIT | decoding (ING-104) | |
| `puremagic` | MIT | sniffing (ING-021) | |
| `py3langid` | BSD-3-Clause | language (ING-172) | ships its model data; no download; floor `>=0.4.0,<0.5`, from which it loads its model with `np.load(..., allow_pickle=False)` (Task 2's report, section 8) |
| `dateparser` | BSD-3-Clause | body dates (ING-160) | brings `regex` (`Apache-2.0 AND CNRI-Python`, D-115), `python-dateutil` 4.x (no `six`), `pytz`, `tzlocal`, `tzdata`; not in the phase map's list, added here because spec 03 section 10.1 names it |
| `regex` | `Apache-2.0 AND CNRI-Python` (D-115) | path-rule regexes (ING-181) | also brought by `dateparser`; a direct dependency so that the registry compiles a path rule's `regex` with the engine the metadata step matches it with (VERSION0), under one time budget per path (CH-130) |
| `tokenizers` | Apache-2.0 | sizing tokenizer (MOD-075) | brings `huggingface-hub` (and through it `fsspec`, `tqdm`, `click`, `pyyaml` and `httpx2`; no `requests` or `certifi`); `tqdm` is on the MPL list (D-045). Kept offline in the parent, where the sizing tokenizer runs, by `Tokenizer.from_file` only, Task 5's scan that `src/` imports no `huggingface_hub` and calls no `from_pretrained`, and Task 13's test that no socket opens. The server process setting `HF_HUB_OFFLINE=1` and `TRANSFORMERS_OFFLINE=1` at start is SEC-121's (P3); the scrubbed child environment carries those two flags (SEC-090, Task 8) and no other `HF_*` variable `hf-xet` stays, its MPL-2.0 crates named in NOTICE (D-119) |

No optional extra is added in P2 (`[codepack]` and `[sentences]` are M7), so M0's R-56 item
(the first extra installed and licence-scanned in CI) stays open for the phase that adds one.

## File structure

| Path | Task | What |
|---|---|---|
| `docs/specs/02-storage.md`, `03-ingestion.md`, `04-retrieval-tiers.md`, `12-configuration.md`, `15-security-and-privacy.md`, `16-roadmap.md`, `docs/plans/2026-11-29-m1-phases.md`, `docs/decisions/decision-log.md` (D-114), `docs/changes.md` | 1 (done in planning) | Spec clarifications |
| `docs/research/supply-chain/2026-12-p2-parser-packages.md` | 2 (done in planning) | Release histories, licences, bundled components, wheel matrix |
| `docs/research/13-os-download-metadata.md`, `docs/specs/01-data-model-and-provenance.md` | 3 (done in planning) | Spec 01 section 4 (DAT-031 to DAT-033) |
| `tests/conftest.py` (`SUITE_TABLE`: `tests/security`, `tests/models`, `tests/ingest/parsers`), `tests/security/__init__.py`, `tests/models/__init__.py`, `tests/ingest/parsers/__init__.py` | Coordinator, before wave 1 | The three new test directories in their suite |
| `src/retrellysrag/security/secrets.py`, `security/secret_rules.toml`, `tests/support/regex_check.py`, `tests/security/test_secrets.py` | 4 | Secret scan, mask, `mask_text`, the rule-set fingerprint; the nested-quantifier check Task 6 reuses |
| `pyproject.toml`, `uv.lock`, `plugin/runtime/pyproject.toml`, `plugin/runtime/uv.lock`, `supply-chain/register.toml`, `supply-chain/policy.toml`, `supply-chain/README.md` (cutoff and refresh date), `tools/supply_chain/licence_scan.py` (the override table), `NOTICE`, `tests/tools/test_supply_chain.py` | 5 | Dependencies |
| `src/retrellysrag/security/injection.py`, `security/injection_rules.toml`, `tests/security/test_injection.py` | 6 | Injection check |
| `src/retrellysrag/security/redact.py`, `cli/main.py`, `storage/worker.py`, `mcp/__main__.py` (logging set-up only, each), `tests/security/test_redact.py` | 7 | Redaction |
| `src/retrellysrag/security/subproc.py`, `security/gitcmd.py`, `security/zipcheck.py`, `tests/security/test_subproc.py`, `test_gitcmd.py`, `test_zipcheck.py`, `tests/storage/test_worker.py` (`ALLOWED_LAUNCHES` only) | 8 | Hardening |
| `src/retrellysrag/config/keys_ingest.py`, `config/registry.py` (the aggregator line), `ingest/codes.py`, `tiers/codes.py` (`TIR_EMBED_QUEUED` only), `model/codes_shared.py` (`OPS_APPROVAL_PENDING`), `model/errors.py` (catalogue registration lines), `tests/config/test_keys_ingest.py`, `tests/ingest/test_codes.py` | 9 | Keys, error codes and the notices of the write step |
| `src/retrellysrag/storage/migrations/corpus/0002_m1.sql` (`ingest_skips`, the `dead_letters` columns, `reembed_marks`), `storage/ingest_records.py` (with `RootIdentities`), `storage/jobs.py`, `storage/usage.py` (`ingest_skips` under jobs and reports, `reembed_marks` under embeddings), `storage/worker.py` (`JobContext.checkpoint` passes `detail`; `unit_detail`, `unit_details`), `storage/protocols.py` (the `JobQueue` region), `tests/storage/contracts/job_queue_contract.py`, `tests/storage/test_ingest_records.py`, `tests/storage/test_jobs_ingest.py`, `tests/support/db_fixtures.py` (template refresh) | 10 | Schema additions and queue changes |
| `src/retrellysrag/storage/embeddings.py`, `storage/protocols.py` (the `VectorIndex` and `Coverage` region), `storage/chunks.py` (`max_chunk_seq`), `tests/storage/contracts/vector_index_contract.py`, `tests/storage/test_reembed_marks.py` | 36 | Re-embed marks, the write step's count and `max_chunk_seq` |
| `src/retrellysrag/ingest/ignore.py`, `tests/ingest/test_ignore.py` | 11 | Gitignore-style matcher |
| `src/retrellysrag/ingest/roots.py`, `tests/ingest/test_roots.py` | 12 | Roots and identity |
| `src/retrellysrag/models/__init__.py`, `models/sizing.py`, `storage/registry.py` (`create_corpus` keyword), `tests/models/test_sizing.py` | 13 | Sizing tokenizer |
| `src/retrellysrag/ingest/discover.py`, `ingest/sniff.py`, `tests/ingest/test_discover.py`, `test_formats.py` | 14 | Discovery and format detection |
| `src/retrellysrag/ingest/blocks.py`, `assemble.py`, `decode.py`, `formats.py` (with `IngestSettings`, `ParseOptions` and `CorpusHandle`), `parsers/__init__.py`, `parsers/text.py`, `tests/ingest/test_assemble.py`, `test_decode.py`, `tests/ingest/parsers/test_registry.py`, `test_text.py` | 15 | Block model, assembler, format table, registry |
| `src/retrellysrag/ingest/parse_pool.py`, `ingest/parse_child.py`, `tests/ingest/test_parse_pool.py`, `tests/support/parse_fakes.py`, `tests/support/timing.py` (the parse test timeouts, named with their reasons) | 16 | Parser pool |
| `src/retrellysrag/ingest/parsers/pdf.py`, `tests/support/pdf_builder.py`, `tests/ingest/parsers/test_pdf.py` | 17 | PDF |
| `src/retrellysrag/ingest/parsers/office.py`, `tests/support/office_builder.py`, `tests/ingest/parsers/test_office.py` | 18 | Word, PowerPoint, Excel |
| `src/retrellysrag/ingest/parsers/html.py`, `parsers/epub.py`, `parsers/xml.py`, `tests/ingest/parsers/test_html.py`, `test_epub.py`, `test_xml.py` | 19 | HTML, EPUB, XML |
| `src/retrellysrag/ingest/parsers/markdown.py`, `parsers/rtf.py`, `parsers/csv.py`, `parsers/structured.py`, `tests/ingest/parsers/test_text_formats.py`, `test_markdown.py`, `test_rtf.py`, `test_csv.py`, `test_structured.py` | 20 | Text formats |
| `src/retrellysrag/ingest/parsers/email.py`, `parsers/notebook.py`, `tests/support/msg_builder.py`, `tests/ingest/parsers/test_email.py`, `test_notebook.py` | 21 | Email, notebooks |
| `src/retrellysrag/ingest/parsers/code.py`, `ingest/codechunk.py`, `tests/ingest/parsers/test_code.py`, `tests/ingest/test_codechunk.py` | 22 | Code |
| `src/retrellysrag/ingest/tables.py`, `tests/ingest/test_tables.py` | 23 | Tables |
| `src/retrellysrag/ingest/chunker.py`, `tests/ingest/test_chunker.py` | 24 | Structure chunker |
| `src/retrellysrag/ingest/metadata.py`, `tests/ingest/test_metadata.py` | 25 | Metadata |
| `src/retrellysrag/ingest/acquire.py`, `ingest/origin.py`, `tests/ingest/test_acquire.py`, `test_origin.py` | 26 | Acquisition and origin |
| `src/retrellysrag/ingest/document.py`, `ingest/handoff.py`, `ingest/commit.py` and `ingest/propagate.py` (docstrings only), `tiers/indexing.py` (`mark_reembed`, the dense-off orphan, no `embed` for a `reembed`-only delta, the `IndexDelta` docstring), `tests/ingest/test_document.py`, `test_handoff.py`, `tests/tiers/test_indexing.py` (the TIR-025, TIR-026 and TIR-063 changes) | 27 | One document and the hand-off |
| `src/retrellysrag/ingest/sync.py`, `tests/ingest/test_sync.py` | 28 | Sync classification, unchanged-file writes, dry run |
| `src/retrellysrag/ingest/job.py`, `ingest/services.py` (`IngestServices` and the P3 seams of choice 6), `ingest/__init__.py` (handler exports), `engine/jobkinds.py` (`ingest`, `sync`, `document_remove`), `tests/support/worker_entry.py` (`--exit-after-unit`), `tests/support/ingest_fakes.py`, `tests/ingest/test_job.py`, `test_job_resume.py` | 29 | The job: plan, units, states, retries, removal; the seams |
| `src/retrellysrag/ingest/report.py`, `ingest/expiry.py`, `ingest/embed_write.py`, `ingest/job.py` (end of run), `engine/jobkinds.py` (`expiry_pass`), `tests/ingest/test_report.py`, `test_job_end.py`, `test_expiry.py` | 30 | Run report, the write step of the end-of-run `embed` job, expiry pass |
| `src/retrellysrag/ingest/ops.py`, `ingest/__init__.py` (operation exports), `tests/ingest/test_ops.py` | 31 | `ingest`, `sync`, `document_remove` operations; the start estimate (choice 18) |
| `src/retrellysrag/ingest/listing.py`, `ingest/staleness.py`, `tests/ingest/test_listing.py`, `test_staleness.py` | 32 | `document_list`, `staleness_check` |
| `src/retrellysrag/cli/parser.py`, `cli/commands.py`, `cli/secrets.py`, `tests/cli/test_secrets_test.py`, `tests/storage/test_authorizer_scan.py` | 33 | `secrets test`; STO-348 scan |
| `tests/ingest/test_end_to_end.py`, `tests/support/fixture_corpus.py` | 34 | Every format through the job; phase completion |
| `src/retrellysrag/ingest/drafts.py`, `ingest/sentences.py`, `tests/ingest/test_drafts.py`, `test_sentences.py` | 35 | Chunk drafts, packing helpers, sentence splitter |
| `src/retrellysrag/ingest/fingerprint.py`, `tests/ingest/test_fingerprint.py` | 37 | The processing fingerprint (D-114) |

## File ownership

A file is owned by one task per wave. The shared files below are touched by more than one
task, in different waves, by named regions only.

| File | Tasks (wave) | Region |
|---|---|---|
| `tests/conftest.py` | Coordinator, before W1 | `SUITE_TABLE`: the three new directories |
| `storage/worker.py` | 10 (W2), 7 (W3) | `JobContext`'s `detail`, `unit_detail` and `unit_details` pass-through (10); `main`'s logging set-up (7) |
| `storage/jobs.py` | 10 (W2) | `enqueue_in`, the `needs_consent` and `deferred` starts, the consent fields, `find_present_in`, `unit_details`, checkpoint detail, the dead-letter fields |
| `storage/migrations/corpus/0002_m1.sql`, `storage/usage.py`, `tests/support/db_fixtures.py` | 10 (W2) | Every P2 schema addition, `reembed_marks` included; Task 36 adds no schema |
| `storage/protocols.py` | 10 (W2), 36 (W3) | The `JobQueue` region (10); the `VectorIndex` and `Coverage` region (36) |
| `storage/embeddings.py`, `storage/chunks.py` | 36 (W3) | The mark methods, `count_wanting_or_marked`, the mark deletions; `max_chunk_seq` |
| `model/errors.py`, `model/codes_shared.py` | 9 (W2) | Catalogue registration of `ingest/codes.py` and `tiers/codes.py`; `OPS_APPROVAL_PENDING` |
| `tests/support/timing.py` | 16 (W4) | The parse-pool test timeouts |
| `engine/jobkinds.py` | 29 (W9), 30 (W10) | `ingest`, `sync`, `document_remove` (29); `expiry_pass` (30) |
| `ingest/__init__.py` | 29 (W9), 31 (W10) | handler exports (29); operation exports (31) |
| `ingest/job.py` | 29 (W9), 30 (W10) | 30 adds the end-of-run step after U25 is reviewed; `ingest/services.py` is 29's alone |

## Interfaces

The signatures every task builds against. A task may add private helpers and keyword
arguments with defaults; changing one of these is a deviation recorded in the task report and
agreed by the coordinator before connected tasks start.

```python
# security/secrets.py (Task 4)
@dataclass(frozen=True)
class ScanFinding: start: int; end: int; rule_id: str           # code points, end exclusive
@dataclass(frozen=True)
class AllowEntry: reason: str; rule: str | None; path_glob: str | None
    value_sha256: str | None; regex: str | None
@dataclass(frozen=True)
class ExtraRule: id: str; regex: str; group: str | None
@dataclass(frozen=True)
class RuleSet:
    version: str                                                   # from secret_rules.toml
    allowlist: tuple[AllowEntry, ...]; disabled: frozenset[str]; extra: tuple[ExtraRule, ...]
    entropy_min_length: int; entropy_base64_min: float; entropy_hex_min: float; max_line_chars: int
                                        # ingest.secrets settings with defaults, outside the fingerprint (CH-067)
    def fingerprint(self) -> str        # secret_rules_fingerprint, spec 03 section 4 (D-114; SEC-064):
                                        # SHA-256 of model.ids.canonical_json(secret_rules_array(self))
def secret_rules_array(rules: RuleSet) -> list   # spec 03 section 4's `secret_rules` array; Task 37 imports it
def load_rules(settings: Mapping[str, object] | None = None) -> RuleSet   # ingest.secrets.* values
def scan(text: str, rules: RuleSet, *, path: str | None = None) -> list[ScanFinding]
def mask(text: str, findings: Sequence[ScanFinding]) -> str          # SEC-070; len unchanged
def mask_text(text: str) -> str                                      # SEC-080: bundled rules, always on
SECRETS_FOUND_SENTENCE = "The scan reports secrets found; it never reports that none exist."

# security/injection.py (Task 6)
@dataclass(frozen=True)
class InjectionFinding: rule_id: str; severity: Literal["strong", "weak"]; start: int; end: int
@dataclass(frozen=True)
class InjectionResult: suspected: bool; findings: tuple[InjectionFinding, ...]
    @property
    def rule_ids(self) -> tuple[str, ...]                             # sorted, distinct
def injection_rules_version() -> str
def injection_check(text: str) -> InjectionResult                    # SEC-040 verdict
def llm_excluded(native_flags: Iterable[str], *, exclude_from_llm: bool = True) -> bool   # SEC-043

# security/redact.py (Task 7)
def register_credential(value: str) -> None       # plain, URL-encoded and base64 forms (SEC-082)
def redact(message: str) -> str
class RedactFilter(logging.Filter)                # rewrites msg, args, exc_text
def install_redaction(logger: logging.Logger) -> None   # a filter on every handler, now and later
def redact_url(url: str) -> str                   # SEC-083

# security/subproc.py, gitcmd.py, zipcheck.py (Task 8)
def scrubbed_env() -> dict[str, str]              # SEC-090
def kill_tree(pid: int, *, timeout_s: float = 5.0) -> None
@dataclass(frozen=True)
class GitResult: returncode: int; stdout: bytes; stderr: bytes
GIT_READ_COMMANDS: frozenset[str]                 # M1: ls-files, config (--get only); the rest refused until M7 (SEC-093)
def build_git_call(args: Sequence[str], *, hooks_dir: Path) -> tuple[list[str], dict[str, str]]
    # the argument list and environment of SEC-093; raises before any process for a refused command
def run_git(args: Sequence[str], *, cwd: Path, hooks_dir: Path, timeout_s: float = 60.0) -> GitResult
def git_available() -> bool
class ArchiveRefused(Exception): reason: Literal["total_size", "ratio", "member_name"]
def check_zip(data: bytes, *, max_total_bytes: int, max_ratio: float) -> zipfile.ZipFile   # SEC-092

# config/keys_ingest.py and ingest/codes.py (Task 9)
INGEST_SPECS: tuple[KeySpec, ...]                 # spec 12 section 5.3, M1 keys
CODES: tuple[ErrorDef, ...]                       # ING-352 and the ING notices

# storage/ingest_records.py, storage/jobs.py (Task 10)
class IngestRecords:                              # over the caller's transaction
    def __init__(self, txn: ReadTxn | WriteTxn) -> None
    def skip_of(self, canonical_uri: str) -> IngestSkip | None
    def record_skip(self, skip: IngestSkip) -> None
    def clear_skip(self, canonical_uri: str) -> None
    def failure_of(self, canonical_uri: str) -> FailedAttempt | None   # open dead letter with hash and fingerprint
    def last_expiry_pass(self) -> str | None
    def set_last_expiry_pass(self, at: str) -> None
class RootIdentities:                             # root_identities, over the caller's transaction
    def __init__(self, txn: ReadTxn | WriteTxn) -> None
    def get(self, root_name: str) -> RootIdentity | None          # case rule, probed flag
    def record(self, identity: RootIdentity) -> None               # first declaration only
class JobQueue(Protocol), SqliteJobQueue:   # both gain (STO-160, STO-162, STO-167, STO-168); callers use the protocol
    def enqueue_in(self, txn: WriteTxn, kind: str, parameters: dict, cost_class: CostClass, *,
                   priority: int = 0, estimate: dict | None = None, not_before: str | None = None,
                   needs_consent: bool = False, deferred: bool = False, job_id: str | None = None,
                   consent_ref: str | None = None, wait_for: str | None = None,
                   approval_id: str | None = None) -> str
                   # no own transaction; needs_consent wins over deferred (pause_reason 'consent');
                   # job_id None: a new one; wait_for or approval_id without needs_consent: ValueError, no row
    def enqueue(..., needs_consent: bool = False, deferred: bool = False, job_id: str | None = None,
                consent_ref: str | None = None, wait_for: str | None = None,
                approval_id: str | None = None)   # the same new arguments and rules (STO-160)
    def find_present_in(self, txn: ReadTxn | WriteTxn, kind: str, *, fingerprint: str) -> str | None
                   # a job of that kind and parameter `fingerprint` that is queued, or paused (any
                   # reason), with no `cancel` pending; a running job is not present (spec 04 5.3)
    def checkpoint(..., detail: dict | None = None)                # job_checkpoints.detail_json
    def unit_detail(self, job_id: str, unit_key: str) -> dict | None
    def unit_details(self, job_id: str, key_prefix: str) -> list[tuple[str, dict | None]]   # STO-162, unordered; None: a done unit with no detail (CH-073)
    def record_failure(..., content_sha256: str | None = None, processing_fingerprint: str | None = None)
    # finish(job_id, state, result, report) is P1's: the caller reads unit_details first (STO-168)

# storage/embeddings.py, protocols.py (Task 36): VectorIndex gains (spec 02 section 5, Re-embed marks)
    def mark_reembed(self, txn: WriteTxn, index_ids: Sequence[int]) -> int   # one row per id and space, any state; rows added
    def marked(self, txn: ReadTxn, fingerprint: str, *, max_mark_seq: int | None, after: int | None,
               limit: int) -> list[int]          # id order; mark_seq <= max_mark_seq (None: no limit); reads no embeddings
    def count_marked(self, txn: ReadTxn, fingerprint: str, *, max_mark_seq: int | None) -> int
    def max_mark_seq(self, txn: ReadTxn) -> int    # highest mark_seq ever given (AUTOINCREMENT), 0 when none
    def count_wanting_or_marked(self, txn: ReadTxn, fingerprint: str, *, max_chunk_seq: int,
                                max_artifact_seq: int, max_mark_seq: int,
                                skip: Collection[tuple[int, int]] = ()) -> int
        # write step 1's count: distinct index ids within the three limits, not held out by skip,
        # that want a vector (STO-105) or are marked in the space; one SQL count over a union,
        # reads no `vector`. skip: (index id, max_mark_seq at its refusal); an id is held out while
        # it has an entry and no mark in the space above that entry's mark_seq (CH-058)
    def unmark(self, txn: WriteTxn, fingerprint: str, index_ids: Sequence[int]) -> int
    # add and copy_vector delete the id's mark in their space; orphan(txn, ids, *, drop_marks=True)
    # (unindexing, P1's one caller) and delete_space delete marks; the dense-off orphan passes
    # drop_marks=False and keeps them; Coverage gains `marked` (count_marked, no limit, STO-105)
# storage/chunks.py (Task 36)
class ChunkRepo:   # gains (spec 02 section 18; CH-057)
    def max_chunk_seq(self) -> int    # MAX(chunk_seq) of chunks, 0 when empty: the embed bound's chunk_seq

# ingest/ignore.py (Task 11)
class IgnoreRules:
    @classmethod
    def parse(cls, text: str, *, base: str = "") -> IgnoreRules       # base: posix dir relative to root
    def match(self, rel_path: str, *, is_dir: bool) -> bool | None    # None: no rule decided
class IgnoreStack:                                # rules from the root down, last match wins
    def push(self, rules: IgnoreRules) -> IgnoreStack
    def ignored(self, rel_path: str, *, is_dir: bool) -> bool
DEFAULT_EXCLUDES: tuple[str, ...]                 # ING-017

# ingest/roots.py (Task 12)
@dataclass(frozen=True)
class Root: kind: Literal["folder", "file"]; name: str; path: Path; include: tuple[str, ...]
    exclude: tuple[str, ...]; recursive: bool; follow_symlinks: bool; tags: tuple[str, ...]
CaseRule = Literal["fold", "exact"]
def parse_roots(value: object) -> list[Root]       # `ingest.sources`; ING_SOURCE_INVALID
def default_name(path: Path) -> str                # slug of the base name, no suffix; a shared name is refused (CH-089, CH-091)
def probe_case_rule(root: Root) -> tuple[CaseRule, bool]          # rule, probed: the first lettered entry, the root's own name only on its parent's device (CH-089)
def fold_segment(segment: str, rule: CaseRule) -> str              # NFC, then under fold str.casefold and NFC again (CH-089)
def canonical_uri(root: Root, rel_posix: str, rule: CaseRule) -> str   # ING-011, D-075, D-077
def assign_uris(root: Root, rel_paths: Collection[str], rule: CaseRule) -> UriAssignment  # collisions; undecodable names skipped (ING_NAME_UNDECODABLE)
def settle_case_rules(roots, *, read, write, now, record: bool = True) -> CaseRules   # probe outside any transaction; record=False for the dry run
def claim(roots: Sequence[Root], found: Mapping[str, Iterable[Path]]) -> Claims  # (claims, unreadable, vanished): first declared wins by file identity over each root's walk, tags merge (ING-012); an unreadable file keeps its source
def owner_of(roots: Sequence[Root], found: Mapping[str, Iterable[Path]], path: Path) -> Root | None
def check_rename(txn: ReadTxn, old: Root, new: Root) -> None         # ING_ROOT_NAME_FIXED

# models/sizing.py (Task 13)
class SizingTokenizer(Protocol):
    tokenizer_id: str                              # "chars4" or "<name>@<file sha256>"
    def count(self, text: str) -> int
def fix_sizing_tokenizer(name: str, tokenizer_file: Path | None) -> tuple[str, list[Notice]]
def open_sizing_tokenizer(fact: str, *, models_dir: Path) -> SizingTokenizer
    # ING_TOKENIZER_MISSING when the file is absent or its hash differs; the message names the download

# ingest/discover.py, ingest/formats.py (Task 14)
@dataclass(frozen=True)
class FoundFile: root: str; rel_path: str; canonical_uri: str; abs_path: Path; size: int
    mtime_ns: int; format_id: str; tags: tuple[str, ...] = ()     # tags `claim` merges (ING-012)
@dataclass(frozen=True)
class Unreadable: root: str; rel_path: str; canonical_uri: str; is_dir: bool; error: str   # sources kept (ING-013, ING-292)
@dataclass(frozen=True)
class KnownFile: size: int; mtime_ns: int; format_id: str; sniff_version: int   # CH-104, CH-107
@dataclass(frozen=True)
class Skipped: path: str; reason: SkipReason; detail: str | None
@dataclass(frozen=True)
class Discovery: files: tuple[FoundFile, ...]; skipped: tuple[Skipped, ...]; skipped_total: int
    unavailable_roots: tuple[str, ...]; links_skipped: int; warnings: tuple[Notice, ...]
    unreadable: tuple[Unreadable, ...] = ()       # uncapped, unlike `skipped` (CH-103)
def discover(roots: Sequence[Root], case_rules: Mapping[str, CaseRule], settings: IngestSettings, *,
             hooks_dir: Path, never_walk: Collection[Path],
             known: Mapping[str, KnownFile] = {}) -> Discovery
    # KnownFile(size, mtime_ns, format_id, sniff_version) by canonical URI: an unchanged file whose
    # format was detected under today's sniff.SNIFF_VERSION is not opened (ING-031; CH-104, CH-107)
    # no transaction; never_walk: data home, corpus dirs
def detect_format(path: str, head: bytes, *, unknown_text_as_plaintext: bool = True) -> str      # ingest/sniff.py; ING-021, ING-023

# ingest/blocks.py, assemble.py, decode.py, parsers/__init__.py (Task 15)
@dataclass(frozen=True)
class Block: kind: BlockKind; text: str; level: int | None; heading_path: tuple[str, ...] | None
    page_start: int | None; page_end: int | None; page_label: str | None; regions: tuple[Region, ...]
    char_start: int | None; char_end: int | None; table_id: str | None; table: TableGrid | None
    figure_id: str | None; symbol_path: str | None; byte_start: int | None; byte_end: int | None
    code_language: str | None; native: Mapping[str, object]; source_kind: str
@dataclass(frozen=True)
class ParseResult: blocks: tuple[Block, ...]; text: str | None; title: str | None
    author: str | None; date_candidates: tuple[RawDate, ...]; page_count: int | None
    properties: Mapping[str, object]; capabilities: frozenset[str]; warnings: tuple[str, ...]
    parse_status: Literal["ok", "partial", "no_text"]
@dataclass(frozen=True)
class Assembled: text: str; blocks: tuple[Block, ...]   # every block with char and line ranges
def assemble(result: ParseResult) -> Assembled            # ING-110; DAT-100, DAT-101
class Parser(Protocol):
    name: str; version: str
    def parse(self, data: bytes, options: ParseOptions) -> ParseResult
@dataclass(frozen=True)
class FormatEntry: format_id: str; extensions: tuple[str, ...]; sniff: str | None
    module: str; capabilities: frozenset[str]; extra: str | None
FORMATS: Mapping[str, FormatEntry]                                   # ingest/formats.py; ING-100, ING-117
def registry() -> Mapping[str, FormatEntry]
def parser_for(format_id: str, options: ParseOptions) -> Parser    # the pin of ingest.parsers.<id>
def decode(data: bytes) -> tuple[str, int]                          # text, replaced count (ING-104)
def to_json(result: ParseResult) -> dict; def from_json(obj: object) -> ParseResult  # shape-checked

# ingest/parse_pool.py (Task 16)
class ParseRunner(Protocol):
    def parse(self, format_id: str, path: Path, options: ParseOptions) -> ParseResult   # ING_PARSE_*; the child reads the path
class ParsePool:                                  # ParseRunner; workers from ingest.parse_workers
    def __init__(self, *, workers: int, timeout_s: float, work_dir: Path,
                 memory_limit_bytes: int = 2 * 1024**3, _test_parser_files: Sequence[Path] = ()) -> None
    def close(self) -> None                       # kills every child tree
class InlineParseRunner:                          # ParseRunner for unit tests of later tasks only

# ingest/tables.py (Task 23)
def serialize_rows(grid: TableGrid, *, wide_columns: int) -> list[str]     # ING-141
def summary_text(grid: TableGrid, *, summary_rows: int, wide_columns: int) -> str  # ING-144

# ingest/drafts.py, sentences.py (Task 35); chunker.py (Task 24); codechunk.py (Task 22)
@dataclass(frozen=True)
class ChunkDraft: text: str; char_start: int; char_end: int; heading_path: tuple[str, ...]
    block_type: BlockType; index_header: str | None; token_count: int; placement: PlacementDraft
    flags: tuple[str, ...]; section: int
@dataclass(frozen=True)
class ChunkSettings: target: int; maximum: int; minimum: int; overlap: int; splitter: str
    wide_columns: int; max_error_fraction: float
def chunker_version(settings: ChunkSettings, tokenizer_id: str) -> str    # ING-207
def chunk(assembled: Assembled, tokens: SizingTokenizer, settings: ChunkSettings) -> ChunkPlan
@dataclass(frozen=True)
class ChunkPlan: drafts: tuple[ChunkDraft, ...]; tables: tuple[TablePlan, ...]   # row groups and summary
def split_sentences(text: str) -> list[tuple[int, int]]     # one rule set for every language (CH-097)
@dataclass(frozen=True)
class SplitterChoice: name: str; missing_extra: str | None
def effective_splitter(chosen: str, *, runnable: Collection[str] = RUNNABLE_SPLITTERS) -> SplitterChoice
    # the splitter that runs, hashed by chunker_version; the caller adds ING-132's notice (CH-102)
class PlacementIndex: ...                      # PlacementIndex(assembled, encoding="utf-8"), one per version
def placement_for(index: PlacementIndex, start: int, end: int) -> PlacementDraft   # U14-F4, U14-F5
def chunk_code(block: Block, text: str, tokens: SizingTokenizer, settings: ChunkSettings, *,
               index: PlacementIndex | None = None, rel_path: str | None = None, section: int = 0) -> list[ChunkDraft]   # CH-117

# ingest/metadata.py (Task 25)
@dataclass(frozen=True)
class Metadata: title: str; author: str | None; language: str | None
    date_candidates: tuple[DateCandidate, ...]; scope_hints: Mapping[str, ScopeHint]
    tags: tuple[str, ...]; manual_tags: tuple[str, ...]; properties: Mapping[str, object]   # CH-117
    failures: Mapping[str, int] = {}; warnings: tuple[str, ...] = ()   # CH-130
@dataclass(frozen=True)
class MetadataContext: rel_path: str; format_id: str; settings: IngestSettings; ingested_at: datetime
    parser_name: str; parser_version: str; call_tags: tuple[str, ...] = (); root_tags: tuple[str, ...] = ()
    scope_keys: tuple[str, ...]; source_mtime_ns: int | None = None; birthtime: datetime | None = None   # CH-117
def extract_metadata(parsed: ParseResult, text: str, ctx: MetadataContext) -> Metadata

# ingest/acquire.py, origin.py (Task 26)
@dataclass(frozen=True)
class Acquired: content_sha256: str; size: int; mtime_ns: int; temp_path: Path | None   # None: copy failed
    warnings: tuple[str, ...]
def acquire(found: FoundFile, *, tmp_dir: Path) -> Acquired   # one read, hash while copying; ING_FILE_UNSTABLE, ING_FILE_UNREADABLE
def store_original(originals: OriginalsStore, acquired: Acquired) -> PutResult | None
    # after the scan, outside any transaction: put from the temporary copy, then delete the copy;
    # None: a failed copy, the version is `not_stored` (DAT-054; choice 17)
def read_origin(found: FoundFile, *, read_os_metadata: bool, redact_query: bool) -> OriginDraft
def origin_changed(previous: OriginRecord | None, draft: OriginDraft) -> bool          # DAT-037

# ingest/document.py, handoff.py (Task 27)
@dataclass(frozen=True)
class DocumentOutcome: state: Literal["indexed", "skipped_secret", "moved", "reprocess_unavailable"]
    report: PropagationReport | None; counts: Mapping[str, int]; warnings: tuple[str, ...]
def prepare_document(work: DocumentWork, ctx: DocumentContext) -> PreparedDocument | SkippedSecret
    # steps 3 to 7 outside any transaction: parse, assemble, scan, mask, metadata, chunk, injection
    # per chunk, then store_original when the scan passed and the mode is not skip
def commit_document(txn: WriteTxn, prepared: PreparedDocument, ctx: DocumentContext) -> DocumentOutcome
    # step 8: the `indexed` checkpoint's apply; OriginalsStore.record, commit_version or
    # reprocess_version (index_changes marks changed chunks inside it); the outcome carries the
    # document's stage spans and delta.jobs, whose `embed` the job ignores (choice 1)
def build_commit(prepared: PreparedDocument, ctx: DocumentContext) -> DocumentCommit   # the hand-off

# ingest/fingerprint.py (Task 37)
OPTIONS: tuple[OptionKey, ...]                     # spec 03 section 4: key, JSON type, applies to
# encodes with model.ids.canonical_json (D-101's form) and imports secret_rules_array from security
def options_for(format_id: str, capabilities: frozenset[str], settings: IngestSettings) -> dict
    # each value converted to the table's JSON type first (a float key as float, so 2 is written 2.0);
    # M1 has no `git_file` source (git roots are M7), so ingest.git.max_history_commits never applies
def processing_array(*, parser_name: str, parser_version: str, toggles: Mapping[str, str],
                     options: Mapping[str, object], chunker_version: str, sizing_tokenizer: str,
                     secret_rules_fingerprint: str, injection_rules_version: str) -> list
def processing_fingerprint(parser: Parser, format_id: str, settings: IngestSettings, *,
                           chunker_version: str, sizing_tokenizer: str, rules: RuleSet) -> str   # D-114

# ingest/sync.py (Task 28)
SyncClass = Literal["added", "changed", "unchanged", "removed"]
@dataclass(frozen=True)
class WorkItem: cls: SyncClass | Literal["reprocess", "move"]; canonical_uri: str
    found: FoundFile | None; source_id: str | None; moved_from: str | None
@dataclass(frozen=True)
class SyncPlan: items: tuple[WorkItem, ...]; counts: Mapping[str, int]; blocked_roots: tuple[str, ...]
    stale_processing: int; skipped: tuple[Skipped, ...]; touched: tuple[str, ...]
def load_ledger(txn: ReadTxn, roots: Sequence[Root]) -> LedgerView       # one read
def classify(ledger: LedgerView, discovery: Discovery, options: SyncOptions,
             fingerprint_now: Callable[[FoundFile], str]) -> SyncPlan     # hashes outside any transaction
def apply_unchanged(txn: WriteTxn, items: Sequence[WorkItem], originals: OriginalsStore) -> None
    # ING-033's mtime refresh and DAT-053's backfill
RATE_KEYS = ("bytes_read", "elapsed_s")   # top-level keys of a run report that Task 30 writes
def previous_rate(txn: ReadTxn) -> float | None
    # bytes per second of the latest `succeeded` ingest or sync job's run report holding both keys
    # with elapsed_s > 0; None otherwise (ING-032, ING-290; Task 31 imports it)
def dry_run_report(plan: SyncPlan, rate: float | None) -> DryRunReport     # ING-032

# ingest/services.py (Task 29), job.py, report.py (Tasks 29, 30)
@dataclass(frozen=True)
class Estimate: seconds: float; basis: str; detail: Mapping[str, object]   # basis: MOD-066's
class EmbedderPicker(Protocol):
    def pick(self, corpus_uid: str, *, bytes_total: int, chunks_expected: int) -> PickResult | None
class IngestEstimator(Protocol):
    def first_run(self, *, bytes_to_read: int, chunks_expected: int) -> Estimate | None   # ING-290
    def embed_run(self, fingerprint: str, *, chunks: int) -> Estimate                     # TIR-061
@dataclass(frozen=True)
class ConsentRequest: operation: str; corpus_uid: str; job_id: str; cost_class: CostClass
    estimate: Estimate; origin: str; mode: str            # TIR-007's table: ingestion_handoff, eager
@dataclass(frozen=True)
class ConsentOutcome: answer: Literal["approved", "approved_told", "pending", "refused"]
    consent_ref: str | None; approval_id: str | None
class ConsentGate(Protocol):
    def request(self, req: ConsentRequest) -> ConsentOutcome   # spec 13 section 4; never inside a transaction;
                                                               # records any approval, writes no job
    def job_gone(self, approval_id: str) -> None   # the pending request ends `failed` with `job_gone` (OPS-089)
    def after_write(self, job_id: str, approval_id: str) -> Literal["pending", "denied", "cleared"]
        # write step 6, after the job commits: re-reads the request; denied: settle_consent `denied`
        # (the job is cancelled, D-058); otherwise not pending: settle_consent `cleared` (CH-057)
def consent_enqueue_args(outcome: ConsentOutcome) -> tuple[dict, Notice | None]
    # enqueue_in's consent arguments and the notice for an answer other than `refused`; used by
    # the write step (Task 30) and the start operations (Task 31)
@dataclass(frozen=True)
class IngestServices: parse: ParseRunner; picker: EmbedderPicker | None; estimator: IngestEstimator | None
    consent: ConsentGate | None; tokenizer_models_dir: Path; hooks_dir: Path
    # estimator None (no P3 binding yet): the write step writes no `embed` job and says so in the
    # run report. consent None: only a `cpu-heavy` result needs the gate, so a `free` job is
    # written and a `cpu-heavy` one is not, with a notice; the work waits for the next run's end
def ingest_job_handler(services: Callable[[JobContext], IngestServices]) -> JobHandler   # kinds ingest, sync

# ingest/embed_write.py (Task 30): spec 04 section 5.3, the write step, for every active or building space
@dataclass(frozen=True)
class EmbedBound: chunk_seq: int; artifact_seq: int; mark_seq: int; count: int   # the job's `bound`
@dataclass(frozen=True)
class WriteStepOutcome: fingerprint: str; job_id: str | None; notices: tuple[Notice, ...]
    result: Literal["dense_off", "present", "nothing", "unbound", "refused", "written", "present_after_all"]
def write_embed_jobs(ctx: JobContext, estimator: IngestEstimator | None, gate: ConsentGate | None, *,
                     origin: str, mode: str, skip: Collection[tuple[int, int]] = ()) -> tuple[WriteStepOutcome, ...]
    # skip: empty at the end of an ingestion run; P4's embed job passes its (id, mark_seq) pairs
    # (CH-057, CH-058), leaving out ids no longer held out
def remove_job_handler() -> JobHandler                                   # kind document_remove (choice 16)
def expiry_pass_due(txn: ReadTxn, *, now: str) -> bool                 # ING-274
def run_expiry_pass(ctx: JobContext, *, source_ids: Collection[str] | None) -> ExpiryReport   # None: every source
def register_expiry_hook(lease: WorkerLease, registry: SqliteRegistry, cfg: ConfigService) -> None

# ingest/ops.py, listing.py, staleness.py (Tasks 31, 32)
def ingest_start(corpus: CorpusHandle, sources: Sequence[Mapping[str, object]], *, remember: bool = True,
                 dry_run: bool = False, defer: bool = False,
                 estimator: IngestEstimator | None = None,
                 consent: ConsentGate | None = None,
                 origin: Literal["user_call", "system"] = "user_call") -> StartResult   # choice 18
def sync_start(corpus: CorpusHandle, *, roots: Sequence[str] = (), dry_run: bool = False,
               reprocess: bool = False, retry_failed: bool = False, allow_mass_removal: bool = False,
               defer: bool = False, estimator: IngestEstimator | None = None,
               consent: ConsentGate | None = None,
               origin: Literal["user_call", "system"] = "user_call") -> StartResult
def document_remove(corpus: CorpusHandle, selector: Selector, *, dry_run: bool, limit: int = 100,
                    cursor: str | None = None) -> RemoveResult
def document_list(corpus: CorpusHandle, filters: ListFilters, *, sort: str = "uri", descending: bool = False,
                  limit: int = 100, cursor: str | None = None) -> ListPage
def staleness_check(corpus: CorpusHandle, *, budget_ms: int) -> Staleness
```

Every other type named above lives in the module of the task that first produces it, beside
the functions that return it: `IngestSettings` (the effective `ingest.*` values) and
`ParseOptions` in `ingest/formats.py` (Task 15); `TableGrid`, `Region`, `BlockKind`, `RawDate`
in `ingest/blocks.py` (15); `ChunkPlan`, `TablePlan`, `PlacementDraft` in `ingest/drafts.py`
(35); `DateCandidate`, `ScopeHint`, `MetadataContext` in `ingest/metadata.py` (25);
`OriginDraft` in `ingest/origin.py` (26); `DocumentWork`, `DocumentContext`, `PreparedDocument`,
`SkippedSecret` in `ingest/document.py` (27); `LedgerView`, `SyncOptions`, `DryRunReport` in
`ingest/sync.py` (28); `RunReport`, `ExpiryReport` in `ingest/report.py` and `ingest/expiry.py`
(30, with a minimal `RunReport` from 29); `EmbedBound`, `WriteStepOutcome` in
`ingest/embed_write.py` (30); `PickResult`, `Estimate`, `ConsentRequest`,
`ConsentOutcome` in `ingest/services.py` (29); `CorpusHandle` in `ingest/formats.py` (15), so
Task 32 needs nothing of Task 31; `OptionKey` in `ingest/fingerprint.py` (37); `StartResult`,
`RemoveResult`, `Selector` in `ingest/ops.py` (31); `ListPage`,
`ListFilters`, `Staleness` in `ingest/listing.py` and `ingest/staleness.py` (32); `IngestSkip`,
`FailedAttempt`, `RootIdentity` in `storage/ingest_records.py` (10); `SkipReason`, `Notice`
where P1 or Task 9 defines them. A task that adds a type a later task uses lists it in its
report.

`CorpusHandle` is the pair of an open corpus store and its effective configuration snapshot
(the user layer with the corpus layer, CFG-003), built by the caller; P3's `ServerContext`
and P6's tools construct it. The operations make no access check and write no audit event:
spec 07's access check (P3) and the audit events and auto-snapshots of OPS-097 and OPS-156
(P5) wrap them where those phases build the callers.

## Execution order and waves

Tasks 1, 2 and 3 were done in the planning session (`start-milestone`: planning finishes the
spec clarifications first), so implementation starts at wave 1, after the coordinator's
`SUITE_TABLE` commit (Global Constraints, Suites). At most four tasks in flight. A task starts
when the tasks and reviews its row names are done; no task depends on a task of its own or a
later wave, and the tasks of one wave touch disjoint files (section "File ownership"). P3's
plan is written in its own planning session at check-in C2; P3's waves may then run beside
P2's from C3 on, never mixing files of both phases in one wave (phase map section 1). P3's
tasks that need `security.secrets` (CFG-123, COR-093, SEC-213) start after U1.

| Wave | Tasks | Depends on | Notes |
|---|---|---|---|
| 1 | 4 (secret scan), 5 (dependencies), 8 (hardening), 11 (ignore) | P1, I1, Tasks 1 to 3, the owner's answers to Task 2, the `SUITE_TABLE` commit | 5 is the only task touching `pyproject.toml` and the locks |
| 2 | 6 (injection), 9 (keys and codes), 10 (schema and queue), 15 (blocks, format table, registry) | U1 for 6; U2 for 15 | 6 imports Task 4's `tests/support/regex_check.py`; 10 owns `storage/worker.py` in this wave |
| — | **Check-in C1** | U1 to U6 reviewed | Security rules, dependencies, keys, schema, the block model |
| 3 | 7 (redaction), 12 (roots), 13 (sizing tokenizer), 36 (re-embed marks) | U1 for 7; U5 for 12 and 36; U2 for 13 | 7 owns `storage/worker.py` in this wave |
| 4 | 14 (discovery), 16 (parse pool), 33 (`secrets test`, STO-348), 35 (drafts, sentences) | U3, U6, U8 for 14; U3, U6 for 16; U1, U4 for 33; U6, U9 for 35 | |
| — | **Check-in C2** | U7 to U14 reviewed | Roots, the tokenizer, the marks, discovery, the parse pool, `secrets test`, chunk drafts; P3's planning session runs here |
| 5 | 17 (PDF), 18 (Office), 25 (metadata), 37 (processing fingerprint) | U6 for all; U3 for 18; U1, U4 for 37 | |
| 6 | 19 (HTML, EPUB, XML), 20 (text formats), 22 (code), 23 (tables) | U6 for all; U3 for 19; U14 for 22 and 23 | |
| — | **Check-in C3** | U15 to U18 reviewed | Every parser but email and notebooks, metadata, the fingerprint, code and tables |
| 7 | 21 (email, notebooks), 24 (chunker), 26 (acquisition, origin), 32 (`document_list`, `staleness_check`) | U17 for 21; U14, U18 for 24; U5, U11 for 26; U5, U8, U11 for 32 | |
| 8 | 27 (one document and the hand-off), 28 (sync) | U1, U4, U10, U12, U15, U16, U19, U20, U21 for 27; U5, U8, U11, U15, U21 for 28 | 27 changes P1's `tiers/indexing.py` and P1's docstrings; 28 builds its corpora through P1's `commit_version`, not Task 27 |
| — | **Check-in C4** | U19 to U24 reviewed | One document end to end; sync and dry run; listing |
| 9 | 29 (job core, seams) | U23, U24 | |
| 10 | 30 (end of run, report, expiry), 31 (operations) | U25 | Neither calls the other: the seams are 29's |
| — | **Check-in C5** | U25 to U27 reviewed | The jobs and operations complete |
| 11 | 34 (every format through the job; completion) | everything | |
| — | **Check-in C6** | U28 reviewed | P2 closes with `close-phase` in a new session |

## Check-ins

| Check-in | After | State at the check-in |
|---|---|---|
| C1 | Waves 1 and 2; U1 to U6 | The parser packages locked with register and NOTICE entries; `scan`, `mask`, `mask_text`, the rule-set fingerprint, `injection_check`, the process, git and archive guards, the matcher; the `ingest` keys and codes and `TIR_EMBED_QUEUED`; schema additions (`reembed_marks` included), `enqueue_in`, the `needs_consent` and `deferred` starts, checkpoint detail; the block model, format table and registry |
| C2 | Waves 3 and 4; U7 to U14 | Redaction, roots and identity, the sizing tokenizer, the re-embed marks in `VectorIndex`, discovery, the parse pool, `secrets test` and STO-348's scan, chunk drafts and sentences; P3's plan written in its own session |
| C3 | Waves 5 and 6; U15 to U18 | PDF, Office, HTML, EPUB, XML and text parsers, metadata, the processing fingerprint, code chunking, tables |
| C4 | Waves 7 and 8; U19 to U24 | Email and notebooks, the chunker, acquisition and origin, listing and staleness, one document through the hand-off with its marks, sync and dry run |
| C5 | Waves 9 and 10; U25 to U27 | The `ingest`, `sync`, `document_remove` and `expiry_pass` jobs with resume, retries, run reports, the end-of-run `embed` job and the P3 seams; the operations |
| C6 | Wave 11; U28 | Completion checks done; the kickoff points to P2's close |

At each check-in no agent is running, every review is audited, everything is committed and
pushed, `ci.yml` ran on the pushed commit, and the kickoff's "Resume here" line is current
(`start-milestone` section 5, step 6).

## Kill and resume tests

| Test | Task | Method | Marker and suite | Timing key | Stop |
|---|---|---|---|---|---|
| `test_unit_details_by_prefix__STO_162`, `test_report_built_from_details_before_finish__STO_162__STO_168` | 10 | In process, as `tests/storage/test_jobs.py`: units commit under `LeaseToken` generation 1, `requeue_orphaned` with generation 2 stands in for the next holder, the job is claimed again and finishes | none; `storage-core` | none | no child |
| `test_document_states_and_resume_at_each_state__ING_002__ING_291` | 29 | A child worker (`tests/support/worker_entry.py --exit-after-unit <unit>`) exits with `os._exit` after the named unit commits; a second child resumes once the first's lease has lapsed | `slow`, `process`; `pipeline` | `LAPSE_S` (the wait before the second child), `HEARTBEAT_S` in the children's configuration (`timing.worker_overrides`) | `procs.stop` on every child, tree and all, in a `finally` |
| `test_resume_after_files_changed__ING_002__ING_063` | 29 | As above, one exit after `doc:3:acquired` | `slow`, `process`; `pipeline` | `LAPSE_S` | `procs.stop` |
| `test_expiry_pass_releases_after_crash_between_commit_and_release__DAT_077` | 30 | As above, the exit after the expiry unit's commit | `slow`, `process`; `pipeline` | `LAPSE_S` | `procs.stop` |
| `test_resumed_run_writes_the_end_of_run_job_after_a_kill__ING_251__TIR_063` | 30 | As above, the exit after the `doc:<n>:indexed` unit of a document whose kept chunk changed its header | `slow`, `process`; `pipeline` | `LAPSE_S` | `procs.stop` |
| `test_end_of_run_writes_one_embed_job_per_space__ING_251__TIR_063` (its resume case), `test_stage_events_per_batch__ING_295` (its earlier-run case) | 30 | In process: the handler stops after the named write (a `LeaseLost` raised by a hook), `requeue_orphaned` with a higher generation, and a second run of the job | none; `pipeline` | none | no child |
| `test_document_remove_job_removes_each_source_as_a_unit__DAT_081` | 29 | In process: the handler is stopped after its second unit (a `LeaseLost` raised by a hook at the third), then `requeue_orphaned` with a higher generation and a second run | none; `pipeline` | none | no child |
| `test_child_exits_when_parent_dies__ING_103` | 16 | A child Python running a pool is killed while its parse child hangs | `slow`; `pipeline` | `PARSE_WATCHDOG_TEST_S` (new in `tests/support/timing.py`: the child's watchdog bound in the test, `parse_timeout_s` plus 10 s) | `procs.stop` on the parent's tree; the test then waits for the parse child's exit with `procs.wait_for` |

## Suggested model and effort per task

Suggestions; the coordinator decides at dispatch and sets both (CLAUDE.md, sub-agents).

| Task | Agent | Model, effort | Why |
|---|---|---|---|
| 1, 3 | spec-writer, then spec-reviewer (done in planning) | Opus, high | Spec clarifications |
| 2 | researcher (done in planning) | Sonnet, high | Release histories and licences |
| 4 | implementer | Opus, high | Security: offsets, no value stored, linear-time patterns, D-114's bytes |
| 5 | implementer | Sonnet, high | Locks, register, NOTICE and the licence scan |
| 6 | implementer | Sonnet, high | Rule data with fixtures and a time bound |
| 7 | implementer | Opus, high | A filter on every handler; credentials in three encodings |
| 8 | implementer | Opus, high | Process trees on three systems; a hostile git repository; archive bombs |
| 9 | implementer | Sonnet, high | Table-driven keys and codes |
| 10 | implementer | Opus, high | Schema amendment, the in-transaction enqueue and its consent start, checkpoint detail |
| 11 | implementer | Sonnet, high | A matcher against the gitignore documentation |
| 12 | implementer | Opus, high | Identity that must never change (D-075, D-077) on three file systems |
| 13 | implementer | Sonnet, high | Small, with a fixed-fact write and a hash check |
| 14 | implementer | Opus, high | Links, junctions, loops, `git ls-files`, unreadable roots, the data home |
| 15 | implementer | Opus, high | Offsets and lines every later task relies on |
| 16 | implementer | Opus, high | Child processes, isolation, watchdogs, Windows job objects |
| 17 | implementer | Opus, high | PDF heuristics with many `[CAL]` values |
| 18, 19, 20, 21 | implementer | Sonnet, high | Contained wrappers with fixtures |
| 22 | implementer | Opus, high | Syntax-tree units, byte offsets in the original encoding |
| 23 | implementer | Sonnet, high | Fixed serialization and summary text |
| 24, 35 | implementer | Opus, high | Chunk identity stability (ING-201, D-106) |
| 25 | implementer | Sonnet, high | Metadata rules |
| 26 | implementer | Opus, high | Hashing while copying, unstable files, platform metadata |
| 27 | implementer | Opus, high | One commit, masking before persistence, P1 code changed, the marks |
| 28 | implementer | Opus, high | Classification, moves, the mass-removal guard |
| 29 | implementer | Opus, high | Resume after a kill, retries, the worker's error classes, the seams |
| 30 | implementer | Opus, high | The end-of-run job's re-check under the fence, expiry under the lease, the report |
| 31 | implementer | Opus, high | Public operations; root declaration, removal selectors, the start estimate |
| 32 | implementer | Opus, high | Public operations; keyset paging under change; a time-boxed check |
| 33 | implementer | Opus, high | A public CLI command that reads secrets and must print none; a security source scan |
| 34 | implementer, then the coordinator | Opus, high | End-to-end fixtures and the completion checks |
| 36 | implementer | Opus, high | A guarded table written in the holder's transactions; the `VectorIndex` contract |
| 37 | implementer | Sonnet, high | A fixed encoding pinned by the spec's golden vectors |

## Error boundaries

Classes as P1 uses them: **retry** (re-queued to the end of the run, up to `ingest.retries`),
**pause**, **fail** (the document ends `failed` and is dead-lettered, or the job ends `failed`
where the row says so), **halt** (the corpus is left alone until `doctor`), **skip** (the
document is reported with a reason; no failure). Each class is tested with an error the real
library or system raises where one can be produced, and an unlisted error is shown not to be
swallowed (`.claude/rules/python.md`).

| Boundary | Error | Class | Task |
|---|---|---|---|
| Parser child (ING-103) | timeout after `ingest.limits.parse_timeout_s` | fail the document, `ING_PARSE_TIMEOUT`, not retried; the child tree is killed and replaced | 16 |
| Parser child | the child exits, hits its memory limit, writes a malformed or oversized answer, or reports any exception | fail the document, `ING_PARSE_FAILED`, not retried; the child is replaced | 16 |
| Parser child | the child cannot be started (`OSError` at spawn) | retry the document, then fail it `ING_PARSE_FAILED`; three spawn failures in a row fail the job with `ING_PARSE_FAILED` naming the cause | 16, 29 |
| Reading the source (ING-063) | size or `mtime_ns` changed during the read; the file vanished or became a directory | retry once (re-queued to the end), then fail `ING_FILE_UNSTABLE` | 26, 29 |
| Reading the source (ING-292) | `PermissionError`, `BlockingIOError`, `TimeoutError`, `InterruptedError`, a Windows sharing or lock violation (`winerror` 32, 33), `EIO`, raised by the source stream (a wrapper keeps source errors apart from copy errors) | retry, then fail `ING_FILE_UNREADABLE` (CH-044) | 26, 29 |
| Reading the source | any other `OSError` from the source stream | fail `ING_FILE_UNREADABLE`, not retried | 26 |
| Writing the temporary copy or placing the original (DAT-054) | `STO_DISK_FULL` or another `OSError` on the copy side | `original_state = not_stored`, warning in the run report; the document goes on | 26, 27 |
| Secret scan (ING-094) | the scan raises | fail the document, `ING_SCAN_FAILED`; nothing of it stored | 27 |
| Platform metadata read (DAT-031) | the attribute or stream is absent, or the file system refuses that kind of metadata | null, not counted | 26 |
| Platform metadata read | an `OSError` while reading it; a value over its size limit or malformed | null, counted, logged at debug (DAT-280) | 26 |
| Third-party calls in the parent (`dateparser`, `py3langid`) | the exceptions each wrapper lists, each tested with a real input | the field is null and counted (DAT-031's rule) | 25 |
| Any per-document step (choice 15) | an exception outside the storage classes: an unlisted library exception, `ValueError` from `check_document`, `LookupError` from `index_changes`, the store's `RuntimeError` for a visible change without an epoch raise, an `IntegrityError` from a guard trigger | fail the document with its code, `ING_DOCUMENT_FAILED` when none fits; the exception's type logged at error, no text; 25 `[CAL]` consecutive such documents fail the job with `ING_DOCUMENT_FAILED` | 27, 29 |
| Document commit | `STO_DB_BUSY` | the job is requeued by the worker's busy rule (STO-347); the resumed job restarts the document at its first unreached state | 29 |
| Document commit | `LeaseLost` | stop; the next holder resumes from the checkpoints | 29 |
| Document commit | `STO_DISK_FULL` | pause, `pause_reason = disk` (the worker's rule) | 29 |
| Document commit | `STO_DB_CORRUPT` | halt (the worker's rule) | 29 |
| Mass-removal guard (ING-041) | the guard trips | skip that root's removals, `ING_MASS_REMOVAL_BLOCKED` in the report; the run goes on | 28 |
| Root enumeration (ING-013) | the root is missing, unmounted or unreadable | the root is `unavailable`; none of its sources change | 14 |
| Directory walk | a link loop with `follow_symlinks`; a path the system cannot open (Windows paths over 260 characters are opened in the extended-length form) | the loop is cut at a directory already visited (`st_dev`, `st_ino`) and counted; an unopenable path is skipped with a reason | 14 |
| `git ls-files` (ING-015) | `git` absent, exits non-zero or times out | the folder falls back to the in-house matcher, with a notice | 14 |
| Sizing tokenizer (spec 03 section 11 step 1) | the recorded file is absent, or its hash differs from the fact | refuse the run, `ING_TOKENIZER_MISSING` naming the download, before any document | 13, 29 |
| `pick_embedder` seam (ING-006) | the picker raises or returns nothing | the run goes on keyword-only; no `embed` job; a notice | 29 |
| `OriginalsStore.record` in the document commit (choice 17) | `FileNotFoundError` (the object moved aside after the `put`) | the transaction rolls back; the document is committed once more `not_stored` with a warning (DAT-054); not a document failure, no step in ING-352's streak | 27 |
| End-of-run `embed` job: `IngestEstimator.embed_run` or `ConsentGate.request` (ING-251) | the seam raises, or is not bound (the gate only matters for a `cpu-heavy` job: with no gate a `free` job is still written) | skip: no `embed` job is written, a notice in the run report, the run still succeeds; the wanting and marked chunks wait for the next run's end | 30 |
| End-of-run `embed` job: consent | `refused` | skip: nothing written, the marks stay (spec 04 section 5.3, step 3) | 30 |
| End-of-run `embed` job: the fenced write | `LeaseLost`, `STO_DB_BUSY`, `STO_DISK_FULL`, `STO_DB_CORRUPT` | the worker's rules, as for a document commit; a resumed run's re-check writes no second job; a pending request left by the stop ends `job_gone` when acted on (OPS-089) | 30 |
| End-of-run `embed` job: present after all | `ConsentGate.job_gone` raises | logged at warning; the run still succeeds; the request stays pending until acted on, which ends it `job_gone` (spec 04 section 5.3, step 5) | 30 |
| A job written `pending` (write step 6, ING-290's start) | `ConsentGate.after_write` raises | logged at warning; the job stays `paused` for consent and `resume` asks again (OPS-017) | 30, 31 |
| Start estimate (ING-290, choice 18) | the estimator raises or returns nothing | the job is classed from the previous run's bytes per second, or `free` with a notice when there is none | 31 |
| Start walk (choice 18) | the 2 s `[CAL]` budget passes | the walk stops; the estimate is partial and says so (scaled by the ledger, or a lower bound with a `cpu-heavy` class on a first run) | 31 |
| Start consent (ING-290) | `refused`; no gate bound | `refused`: no job, `OPS_CONSENT_DECLINED`; no gate: the `cpu-heavy` job is written `paused` `deferred` with a notice | 31 |
| Expiry hook on `on_acquire` | `STO_DB_BUSY` | logged at warning and skipped; the next acquire or run end enqueues the pass | 30 |
| Expiry pass job (ING-274) | `LeaseLost` | stop; the next holder's hook enqueues it again | 30 |
| Dry run over 5 s (ING-032) | — | continues as an in-memory job; nothing written | 28 |
| `document_list` filters | a `path_glob` that does not compile; a range with minimum above maximum | `ING_FILTER_INVALID` | 32 |
| `document_remove` selector | none, more than one, or a pattern that does not compile | `ING_SELECTOR_INVALID` | 31 |

## Carry-forward

| Item | Source | Task |
|---|---|---|
| R9-F9: the expiry pass visits sources with nothing due, so a crash between an expiry commit and its release still releases the original | DAT-077 (phase map 5.1; Q-9) | 30 |
| DAT-104: ingestion computes `line_count` with `line_count_of`; Q-10's cases `""`, `"a"`, `"\n"`, `"a\nb"`, `"a\nb\n"` through the ingestion path | DAT-104 (Q-10) | 15, 27 |
| A re-embed list lost between commit and enqueue; a header change while `index.dense` is off (exit test: after a kill following the commit the chunk's `reembed_marks` row exists, and the resumed run's end writes one `embed` job for the space; a dense off and on cycle leaves the chunk wanting a vector) | Spec 04 open point 13, spec 02 open point 19 (Q-11); settled by Task 1 and CH-054 | 27, 29, 30 |
| The secret-scan and injection fixture sets of spec 14 open point 8 are Task 4's and Task 6's per-rule fixture tables, built at test time | Q-73 | 4, 6 |
| Entropy and scan-rate values: Task 4 records each entropy rule's outcome on its fixtures and the scan rate (JUnit property `scan_mb_per_s`) in its report; spec 15 open point 9 stays open until a measured corpus run, which is a benchmark (ask the owner first) | Q-75 | 4 |
| ING-060's temporary copy is mode `0600` on POSIX | `m1-p1-open-questions.md` (ING-060 row) | 26 |
| STO-160's `enqueue_in`, the `needs_consent` and `deferred` starts, the consent fields (`job_id`, `consent_ref`, `wait_for`, `approval_id`); STO-162's checkpoint detail, `unit_details` and the deletion in `finish`'s transaction; STO-167's hash and fingerprint (null included on a repeat); STO-168's report built from the details read before `finish` | Phase map section 5 (CH-046, CH-054, CH-056) | 10 |
| TIR-025's and STO-093's mark: a changed chunk marked in each space of the corpus, whatever its `state`, in the caller's transaction through `mark_reembed`; with dense off nothing marked and the vectors orphaned | Phase map 5.1 (CH-054, CH-056) | 36, 27 |
| STO-102, STO-103, STO-107, STO-109: the mark deleted by `copy_vector` and `add` (a refused vector included), by unindexing and with its space; the reads `marked`, `count_marked` and `max_mark_seq`, and `unmark` | Phase map 5.1 (CH-054, CH-056) | 36 |
| STO-105: `coverage` counts the marked chunks | Phase map 5.1 (CH-056) | 36, 30 (the run report) |
| ING-253's marked count shown by `corpus_info` (P3) and by `status` with the `sync` hint (P5) | Phase map 5.1 (CH-056) | Not P2: P3 and P5; P2's run report carries the counts |
| STO-160's consent wait of an existing job (`set_consent_wait`, `settle_consent`), which the bound `ConsentGate.after_write` uses for write step 6 | Phase map section 5, STO-160 "P2, P3" (CH-057) | Not P2: P3, with the approvals; P2 tests step 6 through the fake |
| ING-290's consent request through the bound `request_consent`, and the `job_gone` ending | Phase map 5.1's ING-290 row and P3's "From P2" (CH-058) | Not P2: P3 binds them; P2 tests the start's consent through the fake (Task 31) |
| The write step's other triggers: `index.dense` turned on (TIR-028), an `embed` job's empty selection (spec 04 section 5.3 step 1), the end of a `prefix` job (M4) | Spec 04 section 5.3, The write step (CH-056) | Not P2: the phases of TIR-028 and the `embed` job (P4) and M4, calling Task 30's `write_embed_jobs` |
| The `embed` job consuming the marks within its `bound` (spec 04 section 5.3 steps 1 and 5; TIR-063's re-embed after a kill and after a cancelled `embed` job; two jobs over overlapping bounds) and TIR-061's estimate inside that job | TIR-061, TIR-063 are P4's IDs (phase map section 4) | Not P2: P4, with the embed job. P2 tests the marks written, kept, read and deleted by storage, and the write step's bound, count, class, write, re-check and notices against fakes |
| The real `estimate` (MOD-064, MOD-066) bound into `IngestEstimator.embed_run`, and `request_consent` (the `cpu-heavy` case of kind `consent`, OPS-088, OPS-089; CH-055) and the `job_gone` ending bound into `ConsentGate`, with tests carrying ING-251 and TIR-061 (an approval of the end-of-run job makes it `queued`; a denial cancels it with its marks kept) | Phase map 5.1's ING-251 row and P3's "From P2" (CH-056) | Not P2: P3 binds them |
| Re-embed marks in export and snapshot copies (kept with their vectors; dropped with `include_vectors = false`, OPS-101's test); a restore or an import writes no `embed` job | Spec 02 section 5, Re-embed marks; spec 04 section 5.3 (CH-054, CH-056) | Not P2: P5, with export, import, snapshots and restore |
| R7-N3: only `_WriteWatch` calls `set_authorizer` (source scan); the re-install cost waits for P7 | STO-348 | 33 (P7 for the cost) |
| DAT-003's producer clause, tested with the parser fixtures | Phase map section 5 | 17 to 21, 34 |
| DAT-280: an origin lookup failure logs at debug and a failed original copy at warning, both counted in the run report | Phase map 5.1 | 26, 30 |
| DAT-073: `original_stored` by the backfill of DAT-053 | Phase map 5.1 | 28 |
| DAT-082 extends P1's `commit_version` (a source that reappears) | Phase map section 3, "From P1" | 27 |
| DAT-060, DAT-092, ING-140 carried by P2's own ingestion tests | Phase map section 3, "From P1" | 27, 23 |
| Ingestion enqueues only M1 job kinds (`embed` stays queued until P4 registers it) | Phase map section 3, "From P1" | 27, 30 |
| SEC-301's clause for bundled runtime libraries: register and NOTICE entries for `lxml`, `pypdfium2` and `Pillow`, the CNRI-Python entry for `regex`, the licence override for `pypdfium2` and its version rule | Phase map section 5 (D-115, D-116, CH-054) | 5 |
| ING-291's resume (half of RDM-111) on all three systems | Phase map section 3, exit | 29, 34 |
| A register entry with its release history read for every new dependency | M0 lessons | 2, 5 |
| The first optional extra installed and licence-scanned in CI (R-56) | M0 lessons | Not P2: no extra is added |
| Platform skips outside the harness paths (R-27) reviewed when a file is touched | M0 lessons | every task |
| Every lesson of every `docs/plans/m*-lessons.md`: two rounds then stop; allow-list error classifiers tested with real errors; guards fail alone; contract suites cover every obligation; no REPLACE on guarded tables; derived values refreshed on every input change; handed-over items answered in the report; process-starting tests marked `slow`; module state only through `monkeypatch`; reports checked against the tree | M0, P1, I1 lessons | every task; the reviewers' focus |

**Derived values this phase stores** (P1 lesson, "Derived data"): the processing fingerprint
(Task 37's encoder, stored by Task 27, D-114's inputs, recomputed by Task 28's classification on
every sync from the current settings, never cached across settings changes); a re-embed mark
(Task 27 through `index_changes`, written whenever a kept chunk's index text changes while dense
is on, with a `mark_seq` that only grows, deleted by Task 36's storage rules when the vector is
replaced or refused, the chunk unindexed or the space deleted); an `embed` job's `bound` (Task
30, read in the write step and never changed after the job is written); an `ingest_skips` row (Task 27, keyed by hash,
rule fingerprint and scan mode, deleted on any other outcome); `line_count` and `text_sha256` (Task 27, from the
masked text, checked by the repository); a version's `scope_hints`, rule tags and language
(Task 25, recomputed per version); the table summary (Task 23, regenerated whenever its table's
rows change, through P1's artifact rules); `last_expiry_pass` (Task 30). A task that stores one
of these says in its report which input changes refresh it and names the test.

## Review units

Every unit a later task builds on is reviewed before that task starts (CLAUDE.md rule 11).
Every reviewer is a `code-reviewer`. Tasks 1 to 3 were reviewed in planning (the
`spec-reviewer` for the spec edits, the coordinator for the research).

| Unit | Tasks | Model | Focus | Before |
|---|---|---|---|---|
| U1 Secret scan | 4 | Opus high | Mask offsets and `\n` kept; merged overlaps; no value, hash or character of a secret stored or logged; allow-list semantics; keyword-present cases still found; every pattern linear; `secret_rules_fingerprint` byte for byte against spec 03 section 4's golden vector, `reason` left out, `disabled` sorted by code point | Tasks 6, 7, 33, 37; P3's CFG-123, COR-093, SEC-213 |
| U2 Dependencies | 5 | Opus high | Licence scan and register complete for every new package and its transitive ones; the override's version rule; NOTICE lists bundled native components; no copyleft component unread; both locks equal; nothing imports `huggingface_hub` | Tasks 13, 15 |
| U3 Hardening and matcher | 8, 11 | Opus high | The scrubbed environment (the offline flags, case-insensitive names on Windows); the home variables only for `git`; every fixed git argument with a test that fails without it alone; the hostile repository and global configuration; only `ls-files` and `config --get`; trees killed on Windows; archive limits and member names; the MST-020 entries; the matcher against the gitignore documentation | Tasks 14, 16, 18, 19 |
| U4 Injection, keys and codes | 6, 9 | Opus high | Injection verdict rules and the 1 MB bound; `llm_excluded`; key types, ranges, classes, layers and milestones against spec 12; every ING code's `retryable` and hint; `TIR_EMBED_QUEUED` | Tasks 33, 37 |
| U5 Schema and queue | 10 | Opus high | Schema amendment rules (STO-251, STO-252), `reembed_marks` with `mark_seq` `AUTOINCREMENT`, its unique pair and no foreign key; `enqueue_in` in the caller's transaction; `needs_consent` wins over `deferred` on both forms; the consent fields as given and their `ValueError`; `find_present_in` (`queued` or `paused` without a pending `cancel`, never `running`); checkpoint detail and `unit_details` across a resume; the report read before `finish`; the root-identity repository | Tasks 12, 26, 28, 32, 36 |
| U6 Block model | 15 | Opus high | Offsets in code points, lines by DAT-101 and DAT-104, `\r\n` and BOM, determinism across processes, the JSON round trip and its shape check, the format table against the spec | Wave 4 |
| U7 Redaction | 7 | Opus high | `redact` at handler level on message, args, exception text and repr, for child and third-party loggers; every entry point installs it | Phase close |
| U8 Roots | 12 | Opus high | NFC and `casefold` on three file systems; NFC collisions branched on what the file system kept; the probe of ING-019 (root first, then its first entry); overlap and ownership | Tasks 14, 28, 32 |
| U9 Tokenizer | 13 | Sonnet high | The tokenizer fact fixed at creation, its hash checked, refused naming the download; no socket | Task 35 |
| U10 Re-embed marks | 36 | Opus high | One row per id and space, first `marked_at` kept, no upsert or `REPLACE`; deletion at `add` (refused or valid), `copy_vector`, unindexing and space deletion, each in the event's transaction, and none at the dense-off orphan; `count_wanting_or_marked` (each id once, the limits, `skip` pairs held out only without a newer mark, no `vector` read) and `max_chunk_seq`; nothing marked with no space; outside the visible set; the contract suite | Task 27 |
| U11 Discovery | 14 | Opus high | Links, junctions and loops not followed; excluded directories not descended; the data home skipped silently; `git ls-files` limited to the root, global excludes and `.git/info/exclude`; unreadable roots change nothing; content over extension | Tasks 26, 28, 32 |
| U12 Parse pool | 16 | Opus high | Isolated child (`-I`, private working directory, scrubbed environment); timeout kill of the whole tree; the child's watchdog after the parent dies; crash and oversized answers; memory limit; no child left after `close`; Windows job object | Task 27 |
| U13 `secrets test` and STO-348 | 33 | Opus high | A public CLI command that reads secrets: no value printed, no corpus opened, never "no secrets"; STO-348's scan, its limits and planted files | Phase close |
| U14 Drafts | 35 | Opus high | Packing helpers and the sentence splitter; draft fields complete for the hand-off | Tasks 22, 23, 24 |
| U15 Metadata and fingerprint | 25, 37 | Opus high | Date confidence and validity rules; title rules; scope hints and tags; D-114's bytes against spec 03's golden vectors (float form, per-format `options`, keys at their defaults) | Tasks 27, 28 |
| U16 Parsers I | 17, 18 | Opus high | Provenance per format (spec 01 section 7.2); ING-114's rules and `[CAL]` values; hidden content dropped and counted; archive limits; a malformed file per parser; DAT-003 for every supplied field | Task 27 |
| U17 Parsers II | 19, 20 | Opus high | XML entity and network refusal; HTML hidden content; DAT-126 for text formats; a malformed file per parser; DAT-003 | Task 21 |
| U18 Code and tables | 22, 23 | Opus high | Code units and byte offsets in the original encoding; table serialization, row groups and the fixed summary | Task 24 |
| U19 Email and notebooks | 21 | Sonnet high | Email and notebook structure; attachments one level; malformed inputs | Task 27 |
| U20 Chunker | 24 | Opus high | Section 11's steps; boundaries depend only on the section (ING-201); occurrence by heading path (D-106); the hard maximum; the chunker version | Task 27 |
| U21 Acquisition | 26 | Opus high | Hashing while copying; unstable files; origin fields per platform; source and copy errors told apart; `private_dir` and `private_file` | Tasks 27, 28 |
| U22 Listing | 32 | Opus high | Keyset paging under concurrent change; every filter; the budget of `staleness_check` and that it writes nothing | Phase close |
| U23 One document | 27 | Opus high | Steps 3 to 7 outside any transaction and one commit (ING-003, STO-051); the original placed before the write and recorded in it, `not_stored` when it is gone at the commit; nothing unmasked persisted; skip mode leaves no original and no `tmp/` copy; injection flags per chunk without alteration; the marks written in the commit and gone after a rollback; no `embed` for a `reembed`-only delta; the dense-off orphan; reprocess and reappearance | Task 29 |
| U24 Sync | 28 | Opus high | Classification by hash; moves one to one with stored text reused; the guard; `excluded_by_user`; `stale_processing` per format; the skip record consulted only in `skip` mode; `previously_failed`; `reprocess_unavailable`; ownership re-evaluated; the dry run writes nothing | Task 29 |
| U25 Job core | 29 | Opus high | The plan units and per-document states; the picker once after discover; `consent_enqueue_args` for each answer; resume after a kill at each state; retries re-queued to the end; the per-document error rule (D-037) and the 25-document streak; dead letters with hash and fingerprint; no `embed` per document; post-commit releases; the removal job; the worker's error classes; the seams' shapes | Tasks 30, 31 |
| U26 End of run | 30 | Opus high | The write step: none with dense off, the presence rule, the `bound` with its `count` read in one read transaction and an empty `skip`, the distinct count, the fence (a stale lease writes nothing), step 6's `after_write`, the report returned in the `JobOutcome`, class from wanting plus marks, the consent seam outside any transaction with the `job_id`, the fenced re-check and write with the consent fields, `TIR_EMBED_QUEUED` and `OPS_APPROVAL_PENDING`, `job_gone` when present after all, none on a failed run; run report fields and per-document spans (only what this process observed); expiry pass under the lease, its hook and R9-F9 (Q-9's exit test) | Phase close |
| U27 Operations | 31 | Opus high | Root declaration and `remember` through the configuration writer; every error code; the start estimate, its walk budget and `defer`; ING-290's consent before the job is written (the `job_id` fixed first, no transaction during the request, each answer's state); removal selectors, dry-run paging and SEC-322; nothing syncs in the background | Phase close |
| U28 End to end | 34 | Sonnet high | Every format through the real pool and job on three systems; the completion checks' evidence | Phase close |

## Tasks

Every task: read the specs it names and the decision log entries the header lists; write the
tests first and quote the red run; implement; run its suites, then `uv run pytest` on 3.13 and
`uv run ruff check` and `uv run ruff format --check`; write the report to
`docs/plans/reports/m1-p2-task-NN.md` (red run, deviations with the spec text read, handed-over
items each with how it was met and its test, the guard-test-mutant table of
`.claude/agents/implementer.md`); hand back. The coordinator commits by path.

### Task 1: Spec clarifications (done in planning)

**Status:** done in the planning session by `spec-writer` agents and reviewed by the
`spec-reviewer` (reports `docs/plans/reports/m1-p2-task-01-*.md`, reviews under
`docs/specs/reviews/`); committed before wave 1.

- Spec 03 (CH-044, CH-050, CH-054): ING-251 (choice 1), ING-274 (choice 11), ING-295 (choice
  12: spans observed by the process writing the checkpoint; the report read before `finish`),
  ING-352 (choice 15, the streak and what a new `sync` does) and ING-094 (choice 13), ING-292
  and ING-063 (re-queue to the end of the run), the processing fingerprint's and the secret
  rules fingerprint's bytes, golden vectors and the `options` table with JSON types by format
  (D-114), `dateparser` in section 10.1, ING-011's `str.casefold` and ING-019's NFC
  collisions, ING-015's excludes, ING-017's data home, ING-093's skip record and `tmp/` copy,
  ING-115's key, the `document_remove` job kind, ING-061's absent-metadata rule, section 21's
  M7 and later-phase clauses.
- Specs 02 and 04 (CH-045, CH-051, CH-054): the re-embed marks (spec 02 section 5's
  `reembed_marks`, STO-103, STO-107, STO-109; spec 04 sections 2.4, 2.5 and 5.3, TIR-025,
  TIR-026, TIR-061, TIR-063, TIR-125, the `TIR_EMBED_QUEUED` notice and TIR-007's rows for the
  end-of-run job); spec 04 open points 13 and 16 removed; spec 02 section 5's `dead_letters`
  columns, `ingest_skips`, `last_expiry_pass`; STO-160's `enqueue_in` with the `needs_consent`
  and `deferred` starts; STO-162's checkpoint detail and `unit_details`; STO-168's report read
  before `finish`; STO-093; spec 02 open point 19 removed.
- Phase map (CH-046, CH-054): section 1 (P2 depends on P1 and I1 only), section 3 (P3 binds
  `IngestServices`; P5's daily sweep is P2's `expiry_pass`), section 5 (STO-160, STO-162,
  STO-167, STO-168), the section 5.1 rows of choice 6, ING-032, ING-253, ING-271, ING-274,
  ING-311, SEC-322, SEC-066, the `ingest.sources` writer and the mark clauses of TIR-025 and
  STO-102 to STO-109, and section 5.2's SEC-043, SEC-093 and TIR-063 rows.
- Specs 12, 15 and 16 (CH-047, CH-051, CH-052, CH-054): `ingest.ocr.min_chars_per_page` in
  M1; SEC-090's Windows variables; SEC-093's home variables, per-protocol `never` flags, M1
  command set and tests; SEC-301's allow-list, override and its version rule; SEC-043 and the
  M7 clauses marked `parts`.
- D-114 (owner): the processing fingerprint's bytes; D-115 and D-116 (owner): the licences of
  Task 2's "Needs the owner" list.
- Specs 13 and 16 and the phase map (CH-055, owner): the `cpu-heavy` case of approval kind
  `consent` in M1, built in P3.

### Task 2: Review of the parser packages (SEC-302) (done in planning)

**Status:** done in the planning session by a `researcher` (web only):
`docs/research/supply-chain/2026-12-p2-parser-packages.md` (licences, release histories,
bundled native components, the grammar wheel matrix, `py3langid`'s model loading, proposed
register entries, "Needs the owner"). Task 5 uses its proposed entries; the owner's answers to
"Needs the owner" are recorded in the decision log before Task 5 starts.

### Task 3: OS download metadata (done in planning)

**Status:** done in the planning session: `docs/research/13-os-download-metadata.md`, then spec
01 section 4, DAT-031 to DAT-033, open point 1 removed (CH-048), reviewed by the
`spec-reviewer`. Task 26 builds on section 4's read table.

### Task 4: Secret scan and mask

**Requirements:** SEC-060, SEC-061, SEC-063, SEC-065, SEC-066, SEC-070, SEC-080, ING-091.
**Suites:** `pipeline`. **Files:** see "File structure".

**Interfaces:** produces `security/secrets.py` as in "Interfaces". `secret_rules.toml` holds
`version` and one table per rule of spec 15 section 5.1 (`id`, `regex`, optional `group` naming
the value's capture group, `keyword_line` for `secret.aws_secret`), loaded with
`importlib.resources`. `RuleSet.fingerprint()` is spec 03 section 4's
`secret_rules_fingerprint`, encoded as that section writes it (D-114) with `model.ids.canonical_json`;
`secret_rules_array` lives here and Task 37 imports it (`ingest` imports `security`, never the
reverse). `tests/support/regex_check.py` holds the nested-quantifier check (parse with
`re._parser` on 3.12 and 3.13, fail on a repeat inside a repeat), which Task 6 reuses.

- [ ] **Tests first** (`tests/security/test_secrets.py`), each value built at test time:
  - `test_each_rule_matches_its_fixture_and_not_its_near_miss__SEC_060`: one positive and one
    negative string per rule id of section 5.1; the finding covers the value only (a
    `password = hunter2hunter2` line leaves `password = ` readable).
  - `test_entropy_rule_needs_keyword_or_length__SEC_060`: a 24-character base64 token of
    entropy 4.2 on a line with `token` is a finding; the same token alone is not; a
    44-character token of entropy 4.6 alone is.
  - `test_exclusions_and_placeholders_are_never_findings__SEC_061`: a UUID, hex digests of 32,
    40 and 64, a 76-character base64 line, a data URI, `xxxx`, `<your-key>`, `${KEY}`,
    `{{key}}`, `your_api_key`, `changeme`, `AKIAIOSFODNN7EXAMPLE`; and the same UUID and
    64-hex digest after `api_key = ` or `secret:` **are** findings (the exclusion holds only
    without a keyword).
  - `test_allowlist_entry_drops_finding_only_when_every_key_matches__SEC_063`: an entry with
    `rule` and `path_glob` drops a finding only when both match; `value_sha256` matches the
    value's hash; a line with `retrellys:allow-secret` gives none; `rules.disabled` and
    `rules.extra` work.
  - `test_rule_fingerprint_golden_vector__SEC_064`: a `RuleSet` built from spec 03 section 4's
    golden inputs (`rules_version` `"1"`, one allow-list entry with `path_glob`
    `"docs/Straße/*"` and `reason` `"fixture"`, `disabled` given as
    `["secret.jwt", "secret.entropy"]`, no extra rules) encodes to exactly the spec's
    `secret_rules` bytes (written in the test) and `fingerprint()` returns
    `92f1f935e32df2a30e6525029ac3bf85663706d77d432098c40df01bfb588442`; changing the entry's
    `reason` and listing `disabled` in the other order leave it unchanged; changing
    `rules_version`, each allow-list key (`path_glob`, `regex`, `rule`, `value_sha256`), adding
    an allow-list entry, the disabled set, and an extra rule's `id`, `regex` or `group` each
    change it. Planted faults recorded in the report: `reason` kept in the entry; `disabled`
    unsorted; `ensure_ascii=True`.
  - `test_patterns_have_no_nested_quantifier__SEC_065`: each pattern passes
    `tests/support/regex_check.py`, and a planted nested quantifier fails it;
    `test_scan_of_long_lines_skips_entropy__SEC_065`: a line over `max_line_chars` gets no
    entropy finding but keeps prefix-rule findings.
    `test_scan_rate_recorded__SEC_065` (`slow`): the rate on 10 MB is recorded as a JUnit
    property (`scan_mb_per_s`), not asserted (Q-75).
  - `test_report_wording_says_found_never_none__SEC_066`: `SECRETS_FOUND_SENTENCE` equals spec
    15's sentence word for word (read from the spec file) and no module string says "no
    secrets".
  - `test_mask_keeps_length_offsets_and_newlines__SEC_070__ING_091`: a private-key block keeps
    its `\n` in place; overlapping and adjacent findings merge; `len(mask(t)) == len(t)` for
    text with astral characters (code points, not UTF-16).
  - `test_mask_text_always_masks__SEC_080`: `mask_text` masks a token whatever
    `ingest.secrets.mode` says.
- [ ] Implement; run `uv run pytest --suite pipeline`.
- [ ] Report, including the table of rule, fixture and near miss.

### Task 5: Add the parser dependencies

**Requirements:** ING-121, ING-122 (kept), SEC-301 (M1 part: `lxml`, `pypdfium2`, `Pillow`,
`regex`; D-115; D-116). **Suites:** `docs`, and `uv run pytest tests/tools/test_supply_chain.py`.
The owner answered Task 2's "Needs the owner" list (D-115, D-116); read Task 2's report
(`docs/research/supply-chain/2026-12-p2-parser-packages.md`), sections 4, 10, 11 and 13, first.

- [ ] Set the lock cutoff and refresh date together, in the same commit as the lock
  (`supply-chain/README.md`, "Refreshing the lock"), the cutoff on or after 2026-11-30 so `lxml` 6.2.1 is eligible (its advisories), and
  re-check Task 2's section 4 picks at that cutoff; declare `py3langid>=0.4.0,<0.5` and
  `lxml>=6.2.1`; add every runtime package of "New dependencies" to both `pyproject.toml` files
  (runtime group; nothing optional); `uv lock` both projects; the runtime lock holds the same
  releases and hashes.
- [ ] `register.toml`: an entry per new direct dependency from Task 2's proposal; `lxml`'s
  `planned` flag removed and its size filled. `policy.toml` `[licence_unscanned]` for any
  platform-only package no CI system installs. `policy.toml`: `CNRI-Python` in `allow` (D-115),
  and a reviewed per-package licence override table holding `pypdfium2 = "BSD-3-Clause OR
  Apache-2.0"` with the version it was checked at, which `tools/supply_chain/licence_scan.py`
  reads in place of a missing expression, only while the locked version equals the one named,
  and checks against `allow` (D-116; SEC-301, CH-054). Before the lock is committed, read the
  licences of the bundled components Task 2 marked unread (its section 14 item 2) and check
  whether the locked `pypdfium2` wheels for each platform link a GCC runtime (Task 2's report,
  section 10.1); a copyleft component, with or without a runtime exception, stops the task and
  goes to the owner (D-116). The GCC runtime of the musllinux `pypdfium2` wheels is named in the register entry and
  `NOTICE` (D-117); `hf-xet`'s MPL-2.0 crates `colored` and `option-ext` are named in `NOTICE` (D-119). `NOTICE`: `lxml` with
  libiconv (D-108), `regex` with its CNRI part (D-115), and each bundled native component of
  `pypdfium2` and `Pillow` (D-116).
- [ ] Tests: `tests/tools/test_supply_chain.py::test_parser_packages_pass_licence_scan__ING_121`
  runs the licence scan over the installed environment and finds no failure and every new
  package scanned; the existing
  `tests/tools/test_supply_chain.py::test_policy_lists_match_the_specs__SEC_301__ING_122__TIR_282__SEC_302`
  still passes with the new packages, and a planted `pathspec` in a scratch lock still fails the
  scan.
  `tests/tools/test_supply_chain.py::test_licence_override_applies_only_to_its_package_and_version__SEC_301`:
  the override makes `pypdfium2` pass at the named version; the same package at another
  version fails as unknown; a planted package with no expression and no override still fails
  as unknown; an override whose expression is outside `allow` fails.
  `tests/tools/test_supply_chain.py::test_bundled_components_in_register_and_notice__SEC_301`:
  `lxml` with libiconv, `regex` with its CNRI part, and each bundled component of `pypdfium2`
  and `Pillow` (the lists of Task 2's report, section 10, written in the test) are named in
  their package's register entry and in `NOTICE`; a planted removal of one component from each
  fails (D-115, D-116).
  `tests/tools/test_supply_chain.py::test_grammar_wheels_load__ING_246`: each grammar wheel of
  spec 03 section 12 imports and gives a `Language` in the locked `tree-sitter`, `tsx` from
  `tree-sitter-typescript` and both PHP grammars included (Task 2's report, sections 7 and 14
  item 5); spec 03 section 12 states the wheels on every platform from Task 2's matrix and this
  test (CH-066).
  `tests/tools/test_supply_chain.py::test_language_model_loads_without_pickle__ING_121`: the
  installed `py3langid` model file begins with the zip magic of an `.npz` and loads with
  `numpy.load(..., allow_pickle=False)`, keeping SEC-110's intent tested (Task 2's report,
  section 8).
  `tests/tools/test_supply_chain.py::test_no_model_hub_import_in_src__ING_121`: an AST scan of
  `src/` finds no import of `huggingface_hub` and no `from_pretrained` call (`tokenizers` loads
  only a local file, MOD-075), with a planted file showing it fails.
- [ ] Run the four supply-chain scripts (the advisory audit needs the network: ask the
  coordinator, who runs it) and `uv run pytest`.

### Task 6: Injection check

**Requirements:** SEC-040, SEC-043 (M1 part), SEC-045. **Suites:** `pipeline`.

- [ ] **Tests first** (`tests/security/test_injection.py`):
  - `test_each_rule_has_a_match_and_a_near_miss__SEC_045`: rule data from
    `injection_rules.toml`; one fixture that matches and one that does not per rule of spec 15
    section 4.
  - `test_verdict_one_strong_or_two_weak_rules__SEC_040`: one strong finding is suspected; one
    weak is not; two findings of the same weak rule are not; two different weak rules are;
    matching ignores case; offsets are relative to the text passed.
  - `test_patterns_linear_on_adversarial_megabyte__SEC_045` (marked `serial` and `slow`): for
    each rule, 1 MB of text built to stress it is checked in under 1 s; plus the
    nested-quantifier check of `tests/support/regex_check.py` (Task 4) over these patterns.
  - `test_rule_version_is_read_from_the_data_file__SEC_045`.
  - `test_llm_excluded_reads_the_flag_and_the_switch__SEC_043`: true for flags holding
    `injection_suspected` with `exclude_from_llm` true; false otherwise.
- [ ] Implement; run `uv run pytest --suite pipeline`.

### Task 7: Redaction

**Requirements:** SEC-082, SEC-083. **Suites:** `pipeline`, `interfaces`, `storage-process`
(the worker's set-up).

- [ ] **Tests first** (`tests/security/test_redact.py`):
  - `test_registered_key_absent_from_message_exception_and_repr__SEC_082`: register a key; log
    it in a message, as a `%s` argument, inside an exception's text with `exc_info`, and in a
    `repr` of a dict; the captured output (through a handler added after
    `install_redaction`) holds none of the plain, URL-encoded or `base64(user:key)` forms;
    a rule match (Task 4's rules) is masked too. The same holds for a record from the child
    logger `retrellysrag.storage.jobs` and from a third-party logger (`urllib3`) reaching the
    root handlers: the filter sits on the handlers, not on one logger.
  - `test_every_entry_point_installs_the_filter__SEC_082`: the logging set-up of `cli/main.py`,
    `storage/worker.py`'s `main` and the MCP server's start each leaves a `RedactFilter` on
    every handler of the root and `retrellysrag` loggers (call the set-up functions in process;
    no child).
  - `test_redact_url_masks_named_parameters_and_userinfo__SEC_083`: each named parameter, an
    `X-Amz-` parameter, and `user:pw@` are masked; other parameters and the path stay.
- [ ] Implement; run the two suites.

### Task 8: Process, git and archive hardening

**Requirements:** SEC-090, SEC-092, SEC-093. **Suites:** `pipeline`, `storage-process` (the
MST-020 scan's file, `tests/storage/test_worker.py`).

- [ ] **Tests first:**
  - `tests/security/test_subproc.py::test_scrubbed_env_keeps_only_allowed_names__SEC_090`: with
    `monkeypatch` setting `MY_API_KEY`, `GH_TOKEN`, `ANTHROPIC_API_KEY`, `OPENAI_BASE_URL`,
    `AWS_SECRET_ACCESS_KEY`, `DB_PASSWORD`, `HF_HUB_DISABLE_TELEMETRY` and `HF_TOKEN`, the result
    holds only `PATH`, the temporary directory variables, locale variables and SEC-121's two
    offline flags, `HF_HUB_OFFLINE=1` and `TRANSFORMERS_OFFLINE=1`, which it always sets, so a
    child is offline whether or not the server set them; on Windows also the variables SEC-090
    lists for the interpreter (`SYSTEMROOT` and others, CH-047), each only when set, and names
    compared without regard to case (`Path`, `systemroot` and `Tmp` pass; `My_Api_Key` and
    `gh_token` do not); a name holding `KEY`, `TOKEN`, `SECRET`, `PASSWORD` or `CREDENTIAL` is
    dropped even when it is on the list.
  - `test_kill_tree_ends_child_and_grandchild__SEC_090` (`slow`): a child that starts a
    grandchild; both are gone after `kill_tree`, on every system.
  - `tests/security/test_gitcmd.py::test_hostile_configuration_runs_no_script__SEC_093`
    (`slow`): SEC-093's M1 test. A repository whose own configuration, and a global
    configuration under a temporary `HOME` (the home variables pointed at `tmp_path`), each name
    a script that writes a marker file: for `core.fsmonitor`, for a hook (`core.hooksPath` and
    a hook in `.git/hooks`), for `gpg.program` with `log.showSignature = true`, for a `textconv`
    driver named by `.gitattributes`, and as the `core.sshCommand` of a promisor remote (a
    partial-clone remote with `remote.<name>.promisor = true`), with `protocol.ssh.allow=always`
    in the repository configuration. Every M1 call (`ls-files` with discovery's arguments,
    `config --get core.bare`) runs, its argument list holds every fixed argument and its
    environment `GIT_NO_LAZY_FETCH=1`, and no marker file exists. For each script, the report
    records whether an M1 command can trigger it: where one can, the test is shown red with
    that script's fixed argument alone removed (a planted one-line fault in `gitcmd.py`, run in
    a scratch worktree); where none can, the report says so and the next test is that
    argument's guard. Skipped only when `git` is absent, in which case the test asserts
    `git_available()` is false (so CI, which has git, runs it).
  - `test_each_fixed_argument_is_required__SEC_093`: parametrized over every fixed argument and
    variable of SEC-093 (`-c core.fsmonitor=false`, `-c core.hooksPath=<dir>`,
    `-c log.showSignature=false`, `-c protocol.allow=never`, `-c protocol.<name>.allow=never`
    for each of `file`, `git`, `ssh`, `http`, `https`, `ftp`, `ftps` and `ext`, `--no-pager`,
    `GIT_NO_LAZY_FETCH=1`, `GIT_TERMINAL_PROMPT=0`): `build_git_call` returns it for every
    allowed command, and `run_git` passes exactly what `build_git_call` returns (a spy on
    `subprocess.Popen`); the report shows each case red with that argument alone removed.
  - `test_only_m1_subcommands_run__SEC_093`: `["fetch"]`, `["checkout", ...]`,
    `["-c", "x=y", "status"]`, `["status"]`, `["log"]`, `["rev-parse", "HEAD"]`,
    `["describe"]`, `["config", "user.name", "x"]`, `["config", "--get", "--edit"]`,
    `["config", "--unset", "a.b"]` and `["config", "--get", "a.b", "c.d"]` are refused before any
    process starts (a spy on `subprocess.Popen` sees no call); `["config", "--get", "core.bare"]`,
    `["config", "--get", "--null", "--type=bool", "core.bare"]` and `["ls-files", ...]` run.
  - `test_git_reads_global_excludes_only_through_home__SEC_093__ING_015` (`slow`): with the
    home variables pointing at a `tmp_path` home whose global configuration names an excludes
    file, `run_git(["ls-files", "--others", "--exclude-standard", ...])` omits the excluded
    file; the git child's environment holds no variable SEC-090 removes and no `GIT_*`
    variable of the test's environment (`GIT_DIR` set by `monkeypatch` is not passed).
  - `tests/security/test_zipcheck.py::test_archive_limits_and_member_names__SEC_092`: a zip whose
    members total more than the limit, one member with ratio above 100, and members named
    `../evil` and `/abs` are refused with their reasons; a normal `.docx` built in the test
    passes.
  - `tests/storage/test_worker.py`: `ALLOWED_LAUNCHES` gains `retrellysrag/ingest/parse_pool.py`
    and `retrellysrag/security/gitcmd.py` with their reasons (each kills its children before
    returning); the existing scan tests still pass and flag a planted launch elsewhere.
- [ ] Implement; run the suites.

### Task 9: Ingestion keys and error codes

**Requirements:** ING-352. **Suites:** `config`, `pipeline`.

- [ ] **Tests first:**
  - `tests/config/test_keys_ingest.py::test_ingest_keys_match_spec_12_table__CFG_060`: every
    key of spec 12 section 5.3 placed in M1 (section 13: every `ingest.*` key except the M7 ones) is
    registered with its type, default, layers, class (A, B, S, F of section 8), `[CAL]` basis
    and ranges, the URL and git keys included (`ingest.url.allow_private` is an M1 security
    key) and `ingest.ocr.min_chars_per_page` (M1, CH-047); the M7 keys of section 13 (layout,
    the other OCR keys, watch, schedule) are not; the existing CFG-060 mapping test passes.
  - `test_overlap_tokens_at_most_ten_percent_of_target__CFG_103`: the cross-key rule refuses
    `overlap_tokens = 40` with `target_tokens = 350` (CFG-103), at write and at load.
  - `test_pattern_keys_refuse_values_that_do_not_compile__CFG_103`: `ingest.scope.path_rules`,
    `ingest.secrets.allowlist` (`regex`), `ingest.secrets.rules.extra`.
  - `tests/ingest/test_codes.py::test_every_ingest_code_has_message_retryable_hint__ING_352`:
    each code of ING-352 (with choice 13's three) is in the catalogue with a message, a hint
    and `retryable` true exactly for `ING_FILE_UNSTABLE`, `ING_URL_FETCH_FAILED` and
    `ING_FILE_UNREADABLE`; `ING_CASE_COLLISION` and `ING_MASS_REMOVAL_BLOCKED` are notices;
    `ING_DOCUMENT_FAILED`'s hint names `retry_failed` (ING-352, CH-054).
  - `test_write_step_notices_registered__TIR_061`: `TIR_EMBED_QUEUED` (spec 04's notice table,
    raised by Task 30) is in the catalogue as a notice with its message and the hint naming
    `job_cancel` with `pause` (TIR-061, OPS-035); `OPS_APPROVAL_PENDING` (spec 13's notice
    table, raised by Task 30 for a job written pending) is in the catalogue as a notice whose
    hint asks the user to run `retrellys approve` (OPS-080); it is absent before this task (red
    first).
- [ ] Implement `config/keys_ingest.py` in `keys_m1.py`'s style and register it in
  `config/registry.py`; `ingest/codes.py` in `storage/codes.py`'s style; `tiers/codes.py` with
  `TIR_EMBED_QUEUED` only (P4 adds the other TIR codes); `OPS_APPROVAL_PENDING` in
  `model/codes_shared.py` beside the other approval codes.

### Task 10: Schema additions and ingestion records

**Requirements:** carried by later tasks' tests; this task's tests name STO-251, STO-160,
STO-162, STO-167 and STO-168 (their M1 parts, phase map section 5). **Suites:** `storage-core`
(every test here runs in process: "Kill and resume tests"), `storage-process` (the worker's
`JobContext`, whose existing tests live there).

- [ ] **Tests first** (`tests/storage/test_ingest_records.py`, `tests/storage/test_jobs_ingest.py`,
  and the `JobQueue` obligations below added to `tests/storage/contracts/job_queue_contract.py`,
  so every backend runs them: the enqueue forms and their consent fields, `find_present_in`,
  checkpoint detail, `unit_detail` and `unit_details`):
  - `test_m1_script_adds_ingest_records_and_reembed_marks__STO_251`: a fresh corpus has
    `ingest_skips`, the two `dead_letters` columns and `reembed_marks` (`mark_seq` INTEGER
    PRIMARY KEY `AUTOINCREMENT`, `model_fingerprint`, `chunk_seq`, `marked_at`, unique
    (`model_fingerprint`, `chunk_seq`), no foreign key; a deleted top number is not given
    again);
    the script header stays additive; the template database is rebuilt
    (`tests/support/db_fixtures.py`); `usage.unnamed_tables` is empty, with `ingest_skips`
    under jobs and reports and `reembed_marks` under embeddings (STO-301).
  - `test_skip_record_round_trip_and_clear__ING_093`: `record_skip`, `skip_of`, `clear_skip`.
  - `test_skip_row_carries_scan_mode__ING_093`: the mode is stored and returned.
  - `test_failure_carries_hash_and_fingerprint__ING_046__STO_167`: `record_failure(...,
    content_sha256=, processing_fingerprint=)` stores both; a repeat failure sets both to its
    own values, null included, so an earlier attempt's pair never remains (STO-167);
    `failure_of` returns an open row's pair.
  - `test_enqueue_in_commits_with_the_callers_transaction__STO_160`: inside a fenced write the
    job row appears with the commit, with its `not_before` and estimate, and not at all after a
    rollback; `enqueue_in` returns the `job_id` and opens no transaction (a spy on the store's
    `write`).
  - `test_consent_start_wins_on_every_enqueue_form__STO_160`: a job enqueued with
    `needs_consent=True` (the caller's flag: a `paid` job, and a `cpu-heavy` job after a
    `pending` answer) through `enqueue` and through `enqueue_in`, with and without
    `deferred=True`, is `paused` with `pause_reason = 'consent'`.
  - `test_deferred_start__STO_160`: a `free` job enqueued with `deferred=True` through either
    form is `paused` with `pause_reason = 'deferred'`; `resume` makes it `queued`.
  - `test_consent_fields_stored_as_given__STO_160`: a job written through `enqueue` and through
    `enqueue_in` with a given `job_id`, `consent_ref`, `needs_consent=True`, `wait_for='cost'`
    and `approval_id` holds exactly those values and returns that `job_id`; with no `job_id` a
    new one is made; `wait_for` or `approval_id` without `needs_consent` raises `ValueError` on
    either form and writes no row.
  - `test_present_job_found_in_transaction__STO_160`: `find_present_in(txn, "embed",
    fingerprint=f)` returns a `queued` and a `paused` (`consent`, `deferred`, `disk`) `embed`
    job of `f`, and `None` for a `running` one, a job with a `cancel` pending (where P1's
    `control` rules let a `queued` or `paused` job hold one; otherwise the report says the case
    cannot arise), a finished one, another fingerprint or another kind (spec 04 section 5.3,
    step 1); it reads in the
    caller's transaction (a job written earlier in it is found).
  - `test_checkpoint_detail_written_in_unit_transaction__STO_162`: the detail is readable
    through `unit_detail` after the commit, absent after a rollback of the unit; a done unit's
    repeat leaves the detail unchanged; `JobContext.checkpoint(..., detail=)` passes it and
    `JobContext.unit_detail` and `unit_details` read it.
  - `test_unit_details_by_prefix__STO_162`: `unit_details(job, "record:")` returns every done
    unit of that prefix with its detail and no other unit; units committed under `LeaseToken`
    generation 1 stay readable after `requeue_orphaned` with generation 2 and a second run
    that adds more (in process).
  - `test_report_built_from_details_before_finish__STO_162__STO_168`: a job checkpoints three
    units with details under generation 1, is requeued by generation 2, claimed again, and the
    test reads `unit_details` and passes a report built from all three to `finish(job_id,
    "succeeded", result, report)`; the stored run report holds all three and no
    `job_checkpoints` row remains; a `finish` under a stale generation raises `LeaseLost` and
    deletes no checkpoint (in process; red first on P1's code if P1 deletes before writing the
    report).
  - `test_last_expiry_pass_row__ING_274`: absent, set, read.
  - `test_root_identity_recorded_once__ING_019`: `RootIdentities.record` writes the first
    declaration; a second record of the same name is refused.
  - Visible set: `ingest_skips` and `reembed_marks` stay out of STO-151's visible set (no query
    reads them); a write to either alone in a transaction with no epoch raise commits (the
    guard does not roll it back).
- [ ] Amend `0002_m1.sql` (the two columns, `ingest_skips`, `reembed_marks`); add `ingest_skips`
  to `CATEGORY_TABLES["jobs_and_reports"]` and `reembed_marks` to the embeddings category in
  `storage/usage.py`; write `storage/ingest_records.py`; extend the `JobQueue` protocol in
  `storage/protocols.py` and `storage/jobs.py` (both enqueue forms with STO-160's consent
  fields, `find_present_in`) and
  `JobContext` in `storage/worker.py` (its region only).
### Task 11: Gitignore-style matcher

**Requirements:** ING-018. **Suites:** `pipeline`.

- [ ] **Tests first** (`tests/ingest/test_ignore.py`):
  - `test_gitignore_documentation_examples__ING_018`: a table built from the gitignore
    documentation's PATTERN FORMAT examples and its EXAMPLES section (comments, blank lines,
    `\#`, trailing spaces, `!`, leading `/`, trailing `/`, `*`, `?`, `[a-z]`, `**/`, `/**`,
    `a/**/b`), each pattern with paths that match and paths that do not.
  - `test_parent_excluded_file_never_reincluded__ING_018`: `build/` then `!build/keep.txt`
    keeps `build/keep.txt` ignored.
  - `test_stack_applies_last_match_from_root_down__ING_018`.
  - `test_patterns_match_after_nfc_and_case_rule__ING_018__ING_019`: a pattern with a composed
    `é` matches a decomposed name; under `fold` `*.MD` matches `readme.md`, under `exact` it
    does not.
- [ ] Implement `ingest/ignore.py` (stdlib `re`, patterns compiled once, linear).

### Task 12: Roots and source identity

**Requirements:** ING-011, ING-012, ING-014, ING-019. **Suites:** `pipeline`.

- [ ] **Tests first** (`tests/ingest/test_roots.py`), every one on every system with branches
  by the probed rule:
  - `test_folder_and_file_uris_survive_a_move__ING_011`: the same tree at two paths gives the
    same `folder:<name>:<rel>` and `file:<name>` identifiers; the URI uses `/`.
  - `test_nfc_and_case_rule_in_identity__ING_011__ING_019`: a decomposed and a composed `é`
    give one identifier; under a `fold` record `Readme.md` and `README.md` give one, under
    `exact` two.
  - `test_case_rule_probed_once_and_recorded__ING_019`: as ING-019 states, the probe looks up
    the root directory with the letters of its own name's case swapped, or, when that name has
    no letter, the root's first entry whose name has one, and compares `(st_dev, st_ino)`
    (file ID on Windows); the rule is `fold` when the swapped name resolves to the same file.
    The result is stored through `RootIdentities` with `probed = 1`; a second declaration reads
    the record and does not probe (spy); with nothing to test (no letter in the root's name and
    no entry with one) the rule is the system default, recorded as assumed (`probed = 0`). Both
    branches are exercised on every system (a root named with letters; a root named `123` with
    and without a lettered entry). The probe runs before, and its record in one short write
    after, never inside a transaction that walks the tree.
  - `test_moved_fixture_keeps_every_identifier__ING_019`: a fixture tree of mixed-case and
    decomposed names declared under a folding record and then under an exact root of the same
    name: no identifier changes; a collision under `fold` keeps the first in sorted order and
    reports `ING_CASE_COLLISION`.
  - `test_nfc_collision_under_exact_root__ING_019`: two names that differ only in composed and
    decomposed form under an `exact` root give one identifier. The test branches on what the
    file system did after creating both names, not on the platform: when the directory lists
    both (ext4 and NTFS keep them apart), the first in sorted order of the raw names wins and
    the other is reported `ING_CASE_COLLISION`; when it lists one (APFS normalizes), that one
    gets the identifier and nothing is reported.
  - `test_casefold_folds_sharp_s__ING_011`: under `fold`, `Straße` and `STRASSE` give one
    identifier (`str.casefold`, CH-044) and are reported as a collision when both exist.
  - `test_first_declared_root_owns_overlap_and_tags_merge__ING_012`: the first declared root
    owns a file reachable through two roots and both roots' tags merge; overlap is found after
    resolution by file identity (`st_dev`, `st_ino`; ING-012, ING-017), so a second root
    naming the same folder with other letter case on a folding file system, or reaching it
    through a link, still overlaps; when `st_ino` is reported as 0 (monkeypatched `os.stat`),
    the resolved paths decide (CH-057).
  - `test_rename_of_root_with_sources_refused__ING_014`: `check_rename` raises
    `ING_ROOT_NAME_FIXED`; a path change keeps the name and every identifier.
  - `test_default_name_is_unique_slug__ING_011`.
- [ ] Implement `ingest/roots.py`; identity through `model.ids.source_id` (D-101); the record
  through Task 10's `RootIdentities`.

### Task 13: Sizing tokenizer

**Requirements:** MOD-075, MST-127. **Suites:** `pipeline`, `storage-core`.

- [ ] **Tests first** (`tests/models/test_sizing.py`), with a small `tokenizer.json` written by
  the test (a word-level model of a few tokens, built with `tokenizers` in the test):
  - `test_creation_without_tokenizer_file_fixes_chars4__MOD_075`: `fix_sizing_tokenizer(name,
    None)` returns `chars4` and a notice that names the tokenizer and says chunks are counted
    as characters divided by 4; `count("abcdefgh") == 2`.
  - `test_creation_with_file_fixes_name_and_hash__MOD_075`: the fact is
    `<name>@<sha256 of the file>`; `count` uses the file.
  - `test_fact_written_once_at_creation__MST_127`: `create_corpus(..., sizing_tokenizer=)`
    writes `corpus_meta.sizing_tokenizer`; the corpus layer shows it as
    `ingest.chunk.tokenizer` (CFG-037); no later call changes it.
  - `test_missing_file_refuses_with_its_name__MOD_075`: `open_sizing_tokenizer` on a fact
    whose file is absent, and on one whose file's hash differs from the fact, raises
    `ING_TOKENIZER_MISSING` naming the tokenizer and the download; it never falls back to
    `chars4`.
  - `test_create_corpus_without_keyword_fixes_chars4__MST_127`: `create_corpus` with no
    `sizing_tokenizer` records `chars4` with the notice (P3 passes the default embedder's).
  - `test_tokenizer_loads_offline_with_no_socket__MOD_075`: with `socket.socket` and
    `socket.create_connection` monkeypatched to raise, and no `HF_*` variable set,
    `open_sizing_tokenizer` and `count` succeed (`Tokenizer.from_file` only). The sizing
    tokenizer runs in the parent, so its offline guarantee rests on `Tokenizer.from_file`,
    this test and Task 5's import scan, not on the children's environment; the server's
    offline flags at start are SEC-121's (P3).
- [ ] Implement `models/sizing.py`; the `tokenizers` import stays in this module. The default
  name (the profile's default embedder's tokenizer) is P3's (phase map 5.1).

### Task 36: Re-embed marks in `VectorIndex`

**Requirements:** the mark clauses of TIR-025, STO-102, STO-103, STO-105, STO-107 and STO-109
(P1 IDs whose mark clauses phase map 5.1 gives P2; CH-054, CH-056); the write step's reads
(`count_wanting_or_marked`, `max_chunk_seq`; spec 04 section 5.3, spec 02 section 18; CH-057).
**Suites:** `storage-core`. **Wave:** 3.

**Interfaces:** `VectorIndex` and `SqliteVectorIndex` gain `mark_reembed`, `marked`,
`count_marked`, `max_mark_seq` and `unmark` as in "Interfaces", over the `reembed_marks` table
Task 10 adds, and `Coverage` gains `marked`; `add`, `copy_vector`, `orphan` and `delete_space`
delete marks as spec 02 section 5's "Re-embed marks" states (`abort_build` arrives in M3 and
deletes them there). `orphan` gains `drop_marks` (default true, the unindexing of P1's one caller in
`tiers/indexing.py`, STO-103's rule); TIR-025's dense-off orphan, which Task 27 adds, passes
`drop_marks=False`, so it keeps the chunk's marks, which `coverage.marked` and ING-253 go on
counting (spec 02 section 5's deletion list names only unindexing). `count_wanting_or_marked` is write step 1's count and `ChunkRepo.max_chunk_seq`
the bound's `chunk_seq`.

- [ ] **Tests first** (`tests/storage/test_reembed_marks.py`, and the obligations added to
  `tests/storage/contracts/vector_index_contract.py`):
  - `test_mark_written_once_per_space_in_callers_transaction__STO_109__TIR_025`: `mark_reembed`
    inside a fenced write gives one row per id for each space of the corpus, absent after a
    rollback; the write has no filter on the space's `state` (a second space row with
    `state = 'retired'`, written by the test, is marked too; the M3 test with a real `retired`
    space is spec 02's); marking the same id again leaves one row with its `mark_seq` and its
    first `marked_at`; with no space it writes nothing; the statement is `INSERT ... SELECT
    ... WHERE NOT EXISTS`, never an upsert or `REPLACE` (a source scan of `embeddings.py` for
    `ON CONFLICT` and `REPLACE` on `reembed_marks`, with a planted file).
  - `test_add_deletes_mark_valid_or_refused__STO_109`: a valid `add` for a marked id deletes
    its mark in that space in the same transaction; a refused (non-finite) vector deletes it too
    and orphans the id's row (STO-109's exception); a mark of another space stays.
  - `test_copy_vector_deletes_mark__STO_102`.
  - `test_unindexing_deletes_marks_in_every_space__STO_103`: `orphan` of an id marked in a
    space deletes its mark in every space; `orphan(..., drop_marks=False)` (the dense-off
    orphan) keeps it, and `coverage.marked` still counts it.
  - `test_deleting_a_space_deletes_its_marks__STO_107`.
  - `test_marked_and_count_read_marks_only__STO_109`: `marked(fp, max_mark_seq=, after=,
    limit=)` returns ids in id order, pages by `after` and leaves out marks above
    `max_mark_seq` (`None`: no limit); `count_marked` agrees with it for the same limit;
    `max_mark_seq()` is 0 with no mark, grows with each new mark and is unchanged by a second
    mark of the same id; none reads `embeddings` (a statement trace through the connection's
    trace callback); `unmark` deletes only the named ids of that space.
  - `test_coverage_counts_marked__STO_105`: `coverage(fp).marked` equals `count_marked(fp,
    max_mark_seq=None)` (2, then 1 after a valid `add`); a mark of another space is not counted.
  - `test_wanting_or_marked_counted_once_within_bound__ING_251`: `count_wanting_or_marked`
    counts a chunk that both wants a vector and is marked once; leaves out chunks above
    `max_chunk_seq`, artifacts above `max_artifact_seq` (index id `2^62 + artifact_seq`),
    marks above `max_mark_seq` and ids held out by `skip`; an id with a `skip` entry `(id, m)`
    and a mark above `m` is counted again (CH-058); agrees with a brute-force count over
    `wanting` and `marked` on a randomized fixture; reads no `vector` column (the statement
    trace).
  - `test_max_chunk_seq_is_highest_or_zero__ING_251`: `ChunkRepo.max_chunk_seq()` is 0 on an
    empty corpus and the highest `chunk_seq` after inserts.
  - The contract suite runs each obligation above for every `VectorIndex` backend (SQLite in
    M1).
- [ ] Implement in `storage/embeddings.py`, `storage/chunks.py` and `storage/protocols.py`.

### Task 14: Discovery

**Requirements:** ING-010, ING-013, ING-015, ING-016, ING-017, ING-020, ING-021, ING-022,
ING-023, ING-116, ING-117. **Suites:** `pipeline`.

- [ ] **Tests first** (`tests/ingest/test_discover.py`, `test_formats.py`), trees built in
  `tmp_path`:
  - `test_include_exclude_and_excluded_dirs_not_descended__ING_010`: a spy on the directory
    walk shows an excluded directory never listed.
  - `test_unavailable_root_and_missing_file_root_change_nothing__ING_013`: a missing folder
    root and a file root whose file is gone are reported `unavailable`; links and junctions
    (a symbolic link on POSIX; a junction on Windows, made with `mklink /J` through `cmd`, or a
    symbolic link when the runner allows) are not followed unless `follow_symlinks`, and are
    counted.
  - `test_folder_in_work_tree_honours_gitignore__ING_015` (`slow`): with `git` on `PATH`,
    files listed through `run_git(["ls-files", "--cached", "--others", "--exclude-standard",
    "-z", "--", <root>])`, honouring `.gitignore` files, `.git/info/exclude` and a global
    excludes file (a `tmp_path` home); with `PATH` emptied (monkeypatch), the in-house matcher
    reads the `.gitignore` files and `.git/info/exclude` from the work-tree top down, gives the
    same set apart from the global excludes, and adds a notice; a folder outside a work tree
    reads no `.gitignore`.
  - `test_data_home_and_corpus_dirs_never_walked__ING_017`: a folder root that contains the
    data home lists nothing under it (spy on the walk), skips it silently and does not count it
    (`skipped_total` and the skip list unchanged). The refusal of a `file` root or an `ingest`
    path inside them is Task 31's.
  - `test_link_loop_cut_and_counted__ING_013`: with `follow_symlinks`, a link to an ancestor is
    walked once; the loop is counted.
  - `test_long_paths_on_windows__ING_010`: on Windows a file under a path over 260 characters is
    found (extended-length form); elsewhere the same tree is found.
  - `test_retrellysignore_applies_below_its_folder__ING_016`.
  - `test_default_excludes_and_explicit_file_override__ING_017`.
  - `test_oversize_file_skipped_too_large__ING_020`.
  - `test_content_wins_over_extension__ING_021`: a PDF named `.txt` is `pdf`; a `.docx` that
    is a plain zip without Word members is not `docx`.
  - `test_skip_reasons_and_list_cap__ING_022`: `unsupported_format` with extension,
    `legacy_office`, `encrypted`, `archive`, `needs_ocr_extra`, `binary`, `too_large`; 1,001
    skipped files list 1,000 and count all.
  - `test_unknown_text_ingested_as_plain_text__ING_023`: a `.cfg` file of text is `text`; one
    with a NUL in its first 8 KiB is `binary`; with the key false it is `binary`.
  - `test_legacy_office_never_parsed__ING_116`.
  - `test_extension_table_matches_spec__ING_117`: the extensions of Task 15's `FORMATS` equal
    ING-117's list, parsed from spec 03 (`tests/support/spec_tables.py`), case-insensitive.
- [ ] Implement `ingest/discover.py` (no transaction: case rules are passed in) and
  `ingest/sniff.py` (`puremagic` wrapped there; Office and EPUB by member names through
  `security.zipcheck`).

### Task 15: Block model, assembler, decoding, registry, plain text

**Requirements:** ING-100, ING-101, ING-102, ING-104, ING-105, ING-110, DAT-100, DAT-101
(kept), DAT-124. **Suites:** `pipeline`.

- [ ] **Tests first:**
  - `tests/ingest/test_assemble.py::test_blocks_joined_by_blank_line_lists_and_rows_by_newline__ING_110`.
  - `test_offsets_are_code_points__DAT_100`: text with astral characters; `text[s:e]` equals
    each block's text.
  - `test_lines_one_based_inclusive_with_only_newline__DAT_101`.
  - `test_line_count_follows_dat_104_rule__DAT_104`: `""`, `"a"`, `"a\nb"`, `"a\nb\n"`, `"\n"`
    through `assemble`, equal to `storage.chunks.line_count_of`.
  - `test_converted_format_lines_refer_to_extracted_text__DAT_124`.
  - `tests/ingest/parsers/test_registry.py::test_registry_covers_every_format_id__ING_100`:
    the `format_id` list of ING-100, read from spec 03 through `tests/support/spec_tables.py`,
    equals `FORMATS`' keys, and each entry has capabilities and a module path.
  - `test_parser_protocol_returns_only_own_types__ING_101`: an AST scan of `ingest/` outside
    `ingest/parsers/` imports no parser library (`pypdfium2`, `pypdf`, `docx`, `pptx`,
    `openpyxl`, `bs4`, `lxml`, `markdown_it`, `frontmatter`, `striprtf`, `oxmsg`, `nbformat`,
    `ruamel`, `tree_sitter*`, `charset_normalizer`, `puremagic`, `py3langid`, `dateparser`);
    `to_json`/`from_json` round-trip a result and reject a wrong shape.
  - `test_pinned_parser_and_entry_point_extra__ING_102`: `ingest.parsers.text` pins a parser;
    a test-registered entry point (`importlib.metadata` monkeypatched) for a format replaces
    the base parser only while its corpus switch is on.
  - `tests/ingest/test_decode.py::test_decoding_bom_utf8_then_charset_normalizer__ING_104`: BOM dropped; UTF-16 with BOM;
    Latin-1 text; undecodable bytes become U+FFFD and are counted.
  - `tests/ingest/parsers/test_registry.py::test_same_bytes_same_result__ING_105` (`slow`): each fixture is parsed in two child
    Python processes with different `PYTHONHASHSEED` values; the JSON results are equal.
  - `tests/ingest/parsers/test_text.py::test_plain_text_paragraph_offsets__ING_110`: the
    registry routes `text` to the text parser, which gives one paragraph block per run of
    non-blank lines.
- [ ] Implement `ingest/blocks.py`, `assemble.py`, `decode.py`, `formats.py` (the format table
  of choice 7, `IngestSettings`, `ParseOptions` and `CorpusHandle`), `parsers/__init__.py`,
  `parsers/text.py`.

### Task 16: Parser process pool

**Requirements:** ING-103. **Suites:** `pipeline`.

- [ ] **Tests first** (`tests/ingest/test_parse_pool.py`, all `slow`), with test-only parsers
  in `tests/support/parse_fakes.py`, given to the pool by file path through
  `_test_parser_files` (choice 4) for a format id that exists only in the test:
  - `test_child_gets_scrubbed_environment__ING_103__SEC_090`: a parser that returns its
    `os.environ` keys sees no variable SEC-090 removes.
  - `test_timeout_fails_document_and_kills_tree__ING_103`: a parser that sleeps past a 2 s
    test timeout (`PARSE_TIMEOUT_TEST_S`, named in `tests/support/timing.py` with its reason)
    yields `ING_PARSE_TIMEOUT`;
    its process tree is gone (psutil); the next request parses.
  - `test_crash_and_malformed_answer_fail_only_that_document__ING_103`: `os._exit(3)`, a
    `MemoryError`, an answer that is not JSON, one of the wrong shape and one over the size
    bound each give `ING_PARSE_FAILED`; the pool goes on.
  - `test_close_leaves_no_child__ING_103`: after `close()` (and after an exception in the
    caller, through the context manager) no child of the test process remains.
  - `test_workers_default_cores_minus_one_at_most_four__ING_103`.
  - `test_child_is_isolated_from_working_directory__ING_103__SEC_090`: a `json.py` and a
    `retrellysrag/` package planted in the parent's working directory are not imported by the
    child (a marker file stays absent); the child's working directory is the private one.
  - `test_child_exits_when_parent_dies__ING_103`: a parent process (a child Python running a
    pool) is killed while its parse child hangs; the parse child is gone within its watchdog
    bound (`PARSE_WATCHDOG_TEST_S` in `tests/support/timing.py`: `PARSE_TIMEOUT_TEST_S` plus
    10 s), on every system (on Windows through the job object); the parent's tree is stopped
    with `procs.stop` in a `finally`.
  - `test_child_memory_limit__ING_103`: on Linux and Windows a parser that allocates past the
    limit gives `ING_PARSE_FAILED` and the pool goes on; on macOS the test asserts the stated
    gap (no limit) and the document still fails or succeeds without harming the pool.
  - `test_answer_size_bound__ING_103`: an answer over 64 MiB `[CAL]` is refused (CH-101)
    before it is decoded.
- [ ] Implement `ingest/parse_pool.py`, `ingest/parse_child.py` (watchdog, stdin end,
  memory limit), `InlineParseRunner`; Windows `CREATE_NO_WINDOW` and a kill-on-close job object
  through `ctypes`.

### Task 17: PDF parser

**Requirements:** ING-114, ING-115, ING-146, ING-153, ING-331, DAT-102, DAT-122, DAT-123.
**Suites:** `pipeline`.

- [ ] **Tests first** (`tests/ingest/parsers/test_pdf.py`; PDFs from `tests/support/pdf_builder.py`):
  - `test_paragraph_join_hyphenation_and_running_headers__ING_114`: lines with a gap under 1.5
    line heights join; `exam-` + `ple` joins as `example`; a header in the top 8 % of 6 of 8
    pages is dropped, one on 4 of 8 is kept, and none is dropped below 5 pages.
  - `test_outline_gives_heading_path__ING_114`: blocks take the last outline entry at or
    before their page (and position when the destination gives one).
  - `test_font_size_headings_without_outline__ING_114__DAT_123`: a line at 1.2 times the body
    size, under 120 characters and not ending in `.`, is a heading; at most four levels;
    `heading_path_source = heuristic`.
  - `test_pages_one_based_with_labels__DAT_102`.
  - `test_page_without_text_layer_detected__ING_115`: under `ingest.ocr.min_chars_per_page`
    (20) characters and an image object.
  - `test_no_text_and_partial_status__ING_153__DAT_122`: an image-only PDF gives empty text,
    `parse_status = no_text`; a mixed PDF gives `partial` with the unread page count.
  - `test_pdf_tables_are_paragraphs__ING_146`: a ruled grid gives paragraphs, no table block.
  - `test_known_limits_no_outline_and_no_scan__ING_331`.
  - `test_info_and_xmp_supply_title_author_dates__DAT_003`: every value the fixture supplies is
    not null in the result.
  - `test_malformed_pdf_is_a_parse_failure__ING_103`: a truncated file and one with a broken
    cross-reference table raise inside the parser, which the pool turns into `ING_PARSE_FAILED`.
- [ ] Implement `ingest/parsers/pdf.py` (`pypdfium2` for text and boxes, `pypdf` for XMP);
  regions keep PDFium's origin and unit (ING-112).

### Task 18: Word, PowerPoint and Excel

**Requirements:** ING-112, ING-147, ING-333, DAT-120, DAT-121. **Suites:** `pipeline`.

- [ ] **Tests first** (`tests/ingest/parsers/test_office.py`; files from
  `tests/support/office_builder.py`):
  - `test_docx_headings_lists_tables_and_no_pages__DAT_120`: `Heading N` styles give
    headings; tables give a grid; every block has `page_start` null.
  - `test_docx_hidden_runs_dropped_and_counted__ING_095`: a run with `w:vanish` is absent and
    counted (Task 27 sets the chunk flag).
  - `test_pptx_slide_title_shapes_notes_and_native_ids__DAT_121`.
  - `test_xlsx_sheet_without_named_table_is_one_table__ING_147`: the used range is a table, the
    sheet name the first heading-path entry; a named table is its own table; cached values,
    no formulas run.
  - `test_table_and_figure_ids_in_reading_order__ING_112`.
  - `test_footnotes_text_boxes_comments_absent__ING_333`: a fixture with each (raw XML parts
    where the library cannot write them) shows their text absent; the result closes spec 03
    open point 2 (the report says what each library exposes; the coordinator has the spec
    edited, CH row).
  - `test_core_properties_supply_title_author_dates__DAT_003`.
  - `test_zip_bomb_and_malformed_office_fail__SEC_092`: through `check_zip`; a `.docx` whose
    XML part is truncated is a parse failure (ING-103).
- [ ] Implement `ingest/parsers/office.py`.

### Task 19: HTML, EPUB and XML

**Requirements:** SEC-091. **Suites:** `pipeline`.

- [ ] **Tests first** (`test_html.py`, `test_epub.py`, `test_xml.py`):
  - `test_billion_laughs_and_external_entity_inert__SEC_091`: for XML, HTML and an EPUB
    member: no expansion beyond the input, no file read (an entity naming a file in
    `tmp_path`), no connection (a socket patched to fail the test if opened).
  - `test_html_structure_and_dropped_regions__ING_110`: headings, paragraphs, lists, tables, code;
    `nav`, `header`, `footer`, `aside` dropped; `native` DOM path.
  - `test_html_hidden_content_dropped_and_counted__ING_095`: `script`, `style`, comments,
    `hidden`, `display:none`, `visibility:hidden`.
  - `test_html_parse_opens_no_connection__SEC_091`: a page with images, scripts and stylesheets by URL
    parses with the socket guard on (fetching subresources is M7's ING-074).
  - `test_epub_spine_order_and_native_item__DAT_121`: through the HTML parser; never
    `ebooklib`.
  - `test_epub_zip_bomb_and_malformed_fail__SEC_092`: an EPUB over the archive limits is
    refused through `check_zip`; a malformed XHTML member and a malformed XML file are parse
    failures.
  - `test_xml_blocks_per_root_child_with_line__DAT_126`: XML keeps the file's text and line.
  - `test_meta_and_json_ld_dates_supplied__DAT_003`.
- [ ] Implement with one shared safe `lxml` parser factory in `ingest/parsers/html.py`
  (`resolve_entities=False`, `no_network=True`, `huge_tree=False`, `load_dtd=False`).

### Task 20: Markdown, RTF, CSV, JSON, YAML, plain text

**Requirements:** ING-111, DAT-126. **Suites:** `pipeline`.

- [ ] **Tests first** (`tests/ingest/parsers/test_text_formats.py` for the first; one file per
  parser for the rest):
  - `test_text_formats_keep_file_text_and_lines__ING_111__DAT_126`: for plain text, Markdown,
    CSV, JSON and YAML fixtures with `\r\n` and `\r`, the extracted text equals the decoded
    file text with `\n` endings, and a block's line numbers are the file's (XML is Task 19's
    `test_xml_blocks_per_root_child_with_line__DAT_126`, same wave).
  - `test_markdown_front_matter_code_and_pipe_tables__ING_110`: front matter is a block with
    `native.front_matter`; fenced code is `code`; a pipe table is a table.
  - `test_rtf_paragraphs_offsets_only__DAT_126`.
  - `test_csv_one_table_records_and_native_rows__ING_140`; TSV too.
  - `test_json_yaml_blocks_per_key_with_pointer_and_mark__DAT_126`.
  - `test_malformed_text_formats_fail_or_fall_back__ING_103`: invalid JSON, invalid YAML (and a
    YAML alias bomb, refused within the child's limits), a CSV with a ragged row and an RTF
    with unbalanced groups each give a parse failure or the documented fallback, never an
    exception outside the child.
  - `test_front_matter_supplies_title_author_dates_tags__DAT_003`.
- [ ] Implement the four parser modules.

### Task 21: Email and notebooks

**Requirements:** carried by DAT-003 and the end-to-end tests. **Suites:** `pipeline`.

- [ ] **Tests first:**
  - `test_eml_header_block_body_and_attachment_one_level__ING_110`: plain body preferred; HTML body
    through the HTML parser when no plain part; attachments one level deep with
    `native.attachment_name`; `native.message_id` and part index.
  - `test_msg_same_structure_as_eml__ING_110` with `tests/support/msg_builder.py`.
  - `test_notebook_cells_and_outputs_skipped__ING_334`: markdown cells through the Markdown parser,
    code cells as `code`, outputs only with `ingest.notebook.include_outputs`.
  - `test_email_headers_supply_title_author_date__DAT_003`.
  - `test_malformed_email_and_notebook_fail__ING_103`: a MIME message with a broken boundary
    and a notebook that is not valid JSON are parse failures.
- [ ] Implement `parsers/email.py`, `parsers/notebook.py`.

### Task 22: Code parser and code chunking

**Requirements:** ING-113, ING-240, ING-241, ING-242, ING-243, ING-244, ING-245, ING-246,
DAT-103. **Suites:** `pipeline`.

- [ ] **Tests first** (`tests/ingest/parsers/test_code.py`, `tests/ingest/test_codechunk.py`),
  one fixture per bundled grammar:
  - `test_definitions_fitting_maximum_never_split__ING_240`; small siblings merge, never across
    a definition larger than the target.
  - `test_split_definition_pieces_carry_signature_header__ING_241`.
  - `test_code_chunk_fields_and_ranges__ING_242__DAT_103`: path, line and byte ranges in the
    original encoding (a UTF-8 file with a BOM and `\r\n`, a Latin-1 file), `symbol_path`,
    `native.language`.
  - `test_fallback_for_error_heavy_and_unknown__ING_243`: over 30 % error nodes; a language
    with no grammar; `symbol_path` null.
  - `test_code_heading_path_empty__ING_244`.
  - `test_minified_file_skipped_generated__ING_245`.
  - `test_missing_grammar_falls_back_with_notice__ING_246`: a grammar module made unimportable
    (monkeypatch) gives the fallback and a notice naming the language and `[codepack]`; no
    download is attempted (socket guard).
  - `test_code_byte_offsets_survive_bom_and_crlf__ING_113`.
  - `test_unparsable_code_falls_back__ING_243`: a file that is not valid in its language gives
    the fallback, never a failure.
- [ ] Implement: the child (`parsers/code.py`) returns one block per syntax-tree unit with its
  nesting, signature range and byte range; `ingest/codechunk.py` packs in the parent with Task
  35's helpers and splitter.

### Task 23: Tables

**Requirements:** ING-131, ING-140, ING-141, ING-142 (extended), ING-143, ING-144, MST-066,
DAT-148. **Suites:** `pipeline`.

- [ ] **Tests first** (`tests/ingest/test_tables.py`):
  - `test_cell_grid_kept_as_structure__ING_140`: the plan carries every cell's row, column,
    spans, text, header flag and box.
  - `test_row_serialization_pipe_and_wide__ING_141`: 12 columns use pipes, 13 use `name:
    value;`; merged cells repeat; `|` escaped; a line break becomes one space.
  - `test_row_groups_pack_and_header_as_index_header__ING_142`.
  - `test_oversize_row_split_flagged__ING_143`.
  - `test_summary_text_fixed_and_deterministic__ING_144__MST_066`: caption line; `Table: 5 rows,
    3 columns.`; `Columns: a, b, c`; three body rows in ING-141's form.
  - `test_summary_support_links_every_row_group__DAT_148`.
  - `test_tables_off_reads_as_paragraphs__ING_131`.
- [ ] Implement `ingest/tables.py` (row groups packed with Task 35's helpers; an oversize row
  split with its splitter).

### Task 24: Structure chunker

**Requirements:** ING-200, ING-201, ING-202, ING-203, ING-207. **Suites:** `pipeline`.

- [ ] **Tests first** (`tests/ingest/test_chunker.py`), with the `chars4` tokenizer and a
  fixture tokenizer:
  - `test_fixture_boundaries_match_expected__ING_200`: three fixture documents (headings and
    lists; a table and code; an oversize paragraph) give the expected chunk list (text, block
    type, heading path, parent, prev and next).
  - `test_editing_one_section_changes_only_its_chunks__ING_201`.
  - `test_no_chunk_over_maximum_except_indivisible__ING_202`.
  - `test_heading_path_not_in_text_heading_line_kept__ING_203`.
  - `test_chunker_version_hashes_settings__ING_207`: target, maximum, minimum, overlap,
    tokenizer id, splitter and code settings each change the hex part.
  - `test_occurrence_counts_within_heading_path__ING_201`: the same text under two headings is
    0 and 0; twice under one heading 0 and 1 (D-106).
  - `test_whitespace_only_and_empty_documents__DAT_104`: an empty file and one of only
    whitespace give no chunk with empty text; a figure-only document gives its figure chunk.
  - `test_counts_with_the_corpus_tokenizer__ING_006`: token counts come from the
    `SizingTokenizer` passed in, never another counter.
- [ ] Implement `ingest/chunker.py` on Task 35's drafts, helpers and splitter.

### Task 35: Chunk drafts, packing helpers and the sentence splitter

**Requirements:** ING-204 (its review round, CH-100); otherwise carried by ING-200, ING-202 and ING-243 (tests named with them).
**Suites:** `pipeline`, `config`. **Wave:** 4 (choice 8).

- [ ] **Tests first** (`tests/ingest/test_drafts.py`, `test_sentences.py`):
  - `test_packing_fills_to_target_never_past_maximum__ING_202`: units are packed in order to
    the target; a pack never passes the maximum unless one unit alone does (indivisible); a
    pack under the minimum merges with its neighbour within the same section.
  - `test_overlap_bounded_by_setting__ING_200`.
  - `test_sentence_splitter_abbreviations_and_cjk__ING_243`: `e.g.`, `Dr.`, decimals and
    ellipses do not split; `。`, `！`, `？` do; offsets cover the text exactly.
  - `test_draft_fields_complete__ING_200`: a `ChunkDraft` carries every field the hand-off
    needs (Interfaces), and `ChunkSettings` the values ING-207 hashes.
- [ ] Implement `ingest/drafts.py` and `ingest/sentences.py`.

### Task 25: Metadata

**Requirements:** ING-160, ING-161, ING-170, ING-172, ING-181, ING-183, MST-202, DAT-090,
DAT-091. **Suites:** `pipeline`.

- [ ] **Tests first** (`tests/ingest/test_metadata.py`), from `ParseResult` values built in the
  test:
  - `test_every_candidate_stored_with_fields_no_winner__ING_160__DAT_090`: metadata, path and
    body candidates each carry `kind`, `value`, `precision`, `found_in`, `raw_text`, offsets
    (body only), `confidence` and `extractor` with version; at most 10 body mentions, the
    highest-confidence kept; no field marks a winner.
  - `test_implausible_dates_get_low_confidence__ING_161`: 1979-12-31, tomorrow plus one day,
    1970-01-01, 1601-01-01 and 1980-01-01 are stored with confidence 0.1.
  - `test_kind_outside_table_refused__DAT_091`: a candidate kind not in spec 01 section 3's
    table (parsed from the spec) raises `ValueError`.
  - `test_title_order_and_unusable_values__ING_170`: each source in order wins over the later
    ones; `Microsoft Word - x.docx` and `x.pdf` are not usable; a 121-character first line is
    skipped; the file name without extension is the last resort; author order.
  - `test_language_rule_thresholds__ING_172`: a 300-character English paragraph gives `en`;
    150 characters gives null; code and structured formats give null.
  - `test_scope_hint_sources_strongest_wins__ING_181__MST_202`: a metadata key and a path
    rule (with a named capture) for `version`: metadata wins and the origin says so; the git
    source is M7 and absent.
  - `test_tags_normalized_capped_and_merged__ING_183`: lowercased, trimmed, 64 characters, 50
    per source; call, root, path rules and front matter merged.
  - `test_dateparser_and_langid_errors_leave_null__DAT_031`: the wrappers' listed exceptions,
    each raised by a real input where one exists, give a null field and a count; an
    unlisted exception propagates.
- [ ] Implement `ingest/metadata.py` (`dateparser` with `PREFER_DATES_FROM='past'` and
  languages from the detected language; `py3langid`), wrappers per the error-boundary table.

### Task 37: The processing fingerprint

**Requirements:** carried by ING-045 and MST-126 (tests named with them; their map rows are
Tasks 28 and 27). **Suites:** `pipeline`. **Wave:** 5, so Tasks 27 and 28 both build on the real
encoder.

**Interfaces:** `ingest/fingerprint.py` as in "Interfaces" (choice 9; D-114; spec 03 section 4,
"Processing fingerprint", "Secret rules fingerprint" and the `options` table). The `options`
values come from `IngestSettings`; a key not yet registered (spec 12 section 13) enters at the
default the table's spec 12 row gives; `RuleSet.fingerprint()` (Task 4) supplies
`secret_rules_fingerprint` and `injection_rules_version()` (Task 6) the last slot. The arrays are
encoded with `model.ids.canonical_json` (UTF-8 bytes) and `secret_rules_array` is imported from
`security/secrets.py` (Task 4): `ingest` imports `security`, never the reverse, and no second
encoder exists. `options_for` converts each value to the table's JSON type before encoding, so a
float key given as `2` is written `2.0`. M1 has no `git_file` source (git roots are M7), so
`ingest.git.max_history_commits` is absent from every M1 version's `options`.

- [ ] **Tests first** (`tests/ingest/test_fingerprint.py`):
  - `test_golden_vectors__ING_045__MST_126`: slot values passed directly, as spec 03 section 4's
    golden vector states (`options` holds exactly the three keys named): the UTF-8 bytes of the
    `secret_rules` and `processing` arrays equal the spec's, written in the test, and their
    SHA-256 values are `92f1f935e32df2a30e6525029ac3bf85663706d77d432098c40df01bfb588442` and
    `d48c2124496acd8057962a36ebb741629b0ca1b79c911619307a51469b60cbaa`; with
    `ingest.pdf.heading_size_ratio` given as the integer `2` the array holds `2.0` and the value
    is `5445c6d036bb5d15f6b2183fc66e66a67d7e9b46acbe4a81f238dfc7fc46768a`; changing the
    allow-list entry's `reason` and the order of `disabled` change neither value. Planted
    faults recorded, each in a scratch worktree: the type conversion of `options_for` removed;
    `ensure_ascii=True` in `model.ids.canonical_json`; `sort_keys=False` there.
  - `test_options_table_matches_spec__MST_126`: `OPTIONS` equals spec 03's `options` table,
    key by key, with its JSON type and "Applies to", read through `tests/support/spec_tables.py`.
  - `test_options_present_at_default_and_only_for_their_formats__ING_045`: every key of the
    table that applies to a format is present for it, at its default while it is not yet
    registered (`ingest.ocr.engine`, `ingest.ocr.min_confidence`,
    `ingest.git.max_history_commits`, `conflicts.scope_keys`); `ingest.pdf.*` is absent from a
    `docx` version's `options`, `ingest.tables.*` present only for formats with `has_tables`,
    `ingest.git.max_history_commits` absent for `folder` and `file` sources (no `git_file`
    source exists in M1); changing a PDF option changes a PDF fingerprint and leaves a `docx`
    one unchanged.
- [ ] Implement `ingest/fingerprint.py`.

### Task 26: Acquisition and origin

**Requirements:** ING-060, ING-061, ING-063, DAT-030, DAT-031, DAT-032, DAT-033, DAT-036,
DAT-037, DAT-050, DAT-051, DAT-052, DAT-054; DAT-280's clause (carry-forward).
**Suites:** `pipeline`.

- [ ] **Tests first** (`tests/ingest/test_acquire.py`, `test_origin.py`), with P1's originals
  store in `tmp_path`:
  - `test_one_read_hashes_while_copying__ING_060__DAT_050__DAT_051`: a spy on `open` of the
    source (POSIX) or on the reader (Windows, by behaviour: one pass over a file larger than
    the buffer) shows one read; the temporary copy and its directory are created through
    `private_dir` and `private_file` (SEC-220, a spy) and the copy is mode `0600` on POSIX;
    `store_original` from the copy, with no transaction open (a spy on the store's `write`),
    places it under its content-addressed name and deletes the copy; identical bytes add no
    second object (DAT-051), and the same file in two corpora gives two objects.
  - `test_source_and_copy_errors_keep_their_class__ING_292__DAT_054`: a `PermissionError` from
    the source stream raises `ING_FILE_UNREADABLE` (retryable); an `OSError` from the copy side
    gives `temp_path = None` and a warning, and the document goes on `not_stored`.
  - `test_not_stored_still_records_hash_and_origin__DAT_052__DAT_030`.
  - `test_failed_copy_sets_not_stored_and_warns__DAT_054`: the store raises
    `STO_DISK_FULL`; the document goes on with a warning.
  - `test_change_during_read_raises_unstable__ING_063`: a reader hook that appends to the file
    mid-read, one that deletes it, one that replaces it with a directory; `source_mtime_ns`
    recorded is the value read before hashing.
  - `test_origin_fields_per_platform__ING_061__DAT_032`: on each system the test writes the
    platform's download metadata as spec 01 section 4 states it (CH-048; Windows
    `Zone.Identifier` stream, macOS `com.apple.metadata:kMDItemWhereFroms` through `ctypes`
    `setxattr`, Linux `user.xdg.origin.url` and `user.xdg.referrer.url` in a directory whose
    file system takes `user.*`) and reads it back; birth time is filled on Windows and macOS
    and null on Linux; a file with no metadata gives nulls that are not counted; with
    `ingest.origin.read_os_metadata` false nothing is read. The platform reader is injected, so
    the failure path is also tested on every system: a file system that refuses the metadata
    kind (`ENOTSUP` on Linux, an injected refusal elsewhere) gives null not counted, while a
    value over its size limit or malformed is null and counted (DAT-031).
  - `test_non_url_host_value_stored_as_read__DAT_033`: `about:internet`.
  - `test_userinfo_removed_and_query_redacted__DAT_036`.
  - `test_lookup_failure_null_counted_logged_debug__DAT_031__DAT_280`: an `OSError` from the
    attribute read leaves the field null, adds a count and logs at debug on the logger spec 03
    names; a failed copy logs at warning.
  - `test_new_origin_only_when_a_field_differs__DAT_037`.
- [ ] Implement `ingest/acquire.py` (the temporary copy under the corpus's temporary directory,
  a source-stream wrapper that keeps source errors apart, `store_original` for Task 27's
  `prepare_document`, choice 17) and
  `ingest/origin.py` (platform readers behind one function per system, chosen at call time;
  `ctypes` on macOS).

### Task 27: One document and the hand-off

**Requirements:** ING-003, ING-090, ING-092, ING-093, ING-094, ING-095, ING-130, ING-132,
ING-145, ING-184, ING-208, ING-250, ING-251, ING-252, ING-254, ING-270, ING-273, MST-124,
MST-125, MST-126, SEC-041, SEC-044, SEC-071, SEC-072, SEC-073, DAT-059, DAT-060, DAT-070,
DAT-082, DAT-092, DAT-104; the marks of TIR-025, STO-093 and TIR-063 (choice 1) and TIR-026's
`reembed`-only rule. **Suites:** `pipeline`, `storage-core`.

**Interfaces:** `prepare_document` runs steps 3 to 7 outside any transaction: parse (through the
`ParseRunner`), assemble, scan, mask every stored string, metadata, chunk, and the injection
check on each chunk's masked text as the chunks are formed; then, when the scan passed and the
mode is not `skip`, `store_original` places the original (choice 17). A `skip`-mode finding
returns `SkippedSecret`, deletes the temporary copy and leaves nothing in the originals store.
`commit_document` is step 8, the `apply` of the `indexed` checkpoint (choice 3):
`OriginalsStore.record` with the `PutResult` of `store_original` (none for `not_stored`), the
`DocumentCommit` from `build_commit`, then `commit_version` or
`reprocess_version`, inside which `index_changes` marks the changed chunks (choice 1). The
outcome carries the document's stage spans (for Task 30's record checkpoint) and `delta.jobs`;
the job enqueues none of its `embed` names. The fingerprint comes from Task 37.

- [ ] **Tests first** (`tests/ingest/test_document.py`, `test_handoff.py`,
  `tests/tiers/test_indexing.py`), with `InlineParseRunner` and the `chars4` tokenizer:
  - `test_nothing_stored_before_scan__ING_094__ING_001`: the outcome's spans show `parse`
    ending before `scan` starts; a scan that raises leaves no row, no original and no copy in
    `tmp/` and fails `ING_SCAN_FAILED`.
  - `test_prepare_opens_no_transaction__ING_003`: a spy on the store's `write` and `read` sees
    none during `prepare_document`, the original's `put` included (STO-051); the original
    exists before `commit_document`'s transaction opens, and its `originals` row and
    `original_state = 'stored'` are written inside it.
  - `test_failure_after_put_leaves_only_an_unreferenced_object__ING_003`: a commit that fails
    after the `put` leaves the object with no `originals` row and no `stored` version, which
    `collect_unreferenced` (STO-282) then removes.
  - `test_original_gone_before_record_commits_not_stored__DAT_054`: an object deleted between
    the `put` and the commit (the test deletes it) makes `record` raise `FileNotFoundError`; the
    document is committed once more with `original_state = 'not_stored'` and a warning in the
    outcome, no `ING_DOCUMENT_FAILED` dead letter and no step in ING-352's streak; a
    `store_original` that returns `None` commits `not_stored` the same way (choice 17).
  - `test_document_commits_in_one_transaction__ING_003`: a failure injected after the chunk
    writes (monkeypatched `index_changes` raising) leaves no version, chunk, keyword row or
    mark; a reader thread during a commit never sees chunks without keyword rows (a hook
    between the chunk and keyword writes reads through a second connection).
  - `test_secret_masked_in_every_stored_string__ING_090__MST_124__SEC_071`: a token in body
    text across a block boundary, in a table cell, a caption, the title and a date's
    `raw_text`; a scan of every text column of the corpus database finds none of it; offsets
    unchanged.
  - `test_report_and_mask_flag_original_byte_for_byte__ING_092__MST_125__DAT_059`.
  - `test_skip_mode_keeps_previous_current_and_records_skip__ING_093__SEC_074`: a changed file
    in `skip` mode leaves the old version current, writes `ingest_skips` with the hash, the
    rule-set fingerprint and the mode, leaves no new object in `originals/` and deletes the
    temporary copy from `tmp/`; after the mode changes to `mask` the file is parsed and stored
    masked, and the skip row is gone. (A second sync not parsing it is Task 28's.)
  - `test_findings_stored_without_value__ING_094__SEC_072__SEC_073__DAT_060`: rows hold rule,
    offsets, lines and rule version; no column holds the value, its hash or a substring; the
    outcome's counts give findings per rule and per document; a `skip`-mode document's
    findings appear only in the outcome (for the run report), never in a row.
  - `test_hidden_content_affects_chunk_flag__ING_095`.
  - `test_injection_flag_never_alters_and_allow_paths__SEC_041__SEC_044`: a flagged chunk is
    stored, keyword-indexed and returned in the same order as without the flag; an
    `allow_paths` match removes the flag and keeps the event count; with
    `ingest.injection.mode = off` no check runs and no flag is set; a phrase split across two
    chunks is checked per chunk as SEC-040 states.
  - `test_toggles_in_fingerprint_and_missing_extra_notice__ING_130__ING_132__MST_126`: the
    stored fingerprint changes with each input of D-114, each `options` key included (the
    secret mode first); a toggle needing a missing extra adds a notice and a count and changes
    nothing else.
  - `test_summary_handed_off_as_artifact__ING_145`.
  - `test_author_title_language_properties_on_version__ING_184`.
  - `test_chunker_version_change_marks_stale_only__ING_208`.
  - `test_handoff_lists_added_removed_and_header_changes__ING_250__ING_252__ING_254`: kept
    chunks keep ids, vectors (planted rows) and artifacts; only new ids and changed headers
    are listed.
  - `test_reembed_marked_in_the_document_transaction__ING_251__TIR_063`: with a header change
    and a planted vector in the `active` space, the commit writes the chunk's `reembed_marks`
    row, lists it in `reembed`, names no `embed` for it and leaves its old vector not
    orphaned; a rollback leaves no mark; a second change to the same chunk before any
    re-embed leaves one mark with its first `marked_at`; with no embedder assigned (no space)
    the change marks nothing and the chunk wants a vector; the job enqueues no `embed` job
    after the commit. (The mark after a kill is Task 29's resume test.)
  - `tests/tiers/test_indexing.py`: the P1 assertion `delta.jobs == ("embed",)` for a
    `reembed`-only delta becomes `()` (TIR-026), shown red on P1's code in a scratch worktree;
    a new test there, `test_changed_chunk_marked_in_each_space__TIR_025__STO_093`, checks that
    `index_changes` calls `mark_reembed` for each indexed `changed` chunk while dense is on, in
    the caller's transaction, and marks nothing while it is off.
  - `test_dense_off_orphans_changed_vectors__TIR_025__STO_093`: with `index.dense` off a header
    change marks nothing and orphans the vector in every space through `orphan(...,
    drop_marks=False)`, so a mark written earlier while dense was on stays (spec 02 section 5's
    deletion list); turning dense on lists the chunk in
    `wanting`.
  - `test_changed_supersedes_and_history_searchable__ING_270__ING_273__DAT_070`.
  - `test_reappearing_file_reuses_retained_version__DAT_082`: a retained version becomes
    `current` again; an expired one has its text and placements rebuilt; an `added` ledger
    event is written either way.
  - `test_reextraction_adds_date_rows__DAT_092`: a reprocess under a new parser version adds
    candidates and leaves the old ones.
  - `test_line_count_cases_through_ingestion__DAT_104`: `""` (figure-only document), `"a"`,
    `"\n"`, `"a\nb"` and `"a\nb\n"` (Q-10) give the counts `line_count_of` gives, read back
    from `extracted_texts`.
- [ ] Change `tiers/indexing.py` (`mark_reembed` for changed chunks while dense is on, the
  dense-off orphan with `drop_marks=False`, no `embed` for a `reembed`-only delta; the `IndexDelta` docstring at its
  lines 91 to 93, which still describes the list as job parameters) and the docstrings of
  `ingest/commit.py` (lines 73 to 75) and `ingest/propagate.py` (lines 890 to 892) to describe
  the marks (TIR-063, CH-054); each behaviour change red first on P1's code in a scratch
  worktree; implement `ingest/document.py` and `ingest/handoff.py`.

### Task 28: Sync classification and dry run

**Requirements:** ING-030, ING-032, ING-033, ING-040, ING-041, ING-042, ING-043, ING-044,
ING-045, ING-046, DAT-053, SEC-064; DAT-073's clause (carry-forward). **Suites:** `pipeline`.

**Interfaces:** `ingest/sync.py` as in "Interfaces". This task defines the run report's rate:
`RATE_KEYS` (`bytes_read`, `elapsed_s`, top-level keys of the report Task 30 writes) and
`previous_rate(txn)`, which reads them from the latest `succeeded` `ingest` or `sync` job's
`run_reports` row. Task 30 writes the keys and Task 31 imports the reader; neither defines
them again. Its tests plant `run_reports` rows, so nothing here waits on Tasks 29 to 31.

- [ ] **Tests first** (`tests/ingest/test_sync.py`), with corpora built through P1's
  `commit_version` (Task 27 runs in the same wave) and Task 37's real fingerprint:
  - `test_classes_by_hash_not_mtime__ING_030`: a touched file (new mtime, same bytes) is
    `unchanged`; changed bytes with the old mtime and size are not read (stat decides) and
    with a new size are `changed`.
  - `test_touched_file_updates_mtime_only__ING_033`.
  - `test_dry_run_writes_nothing__ING_032`: the database file's bytes, the originals
    directory and the job table are unchanged; counts, paged paths, bytes to read, skips,
    moves and `stale_processing` are returned; with a previous rate a time estimate (bytes to
    read divided by the rate) is added; over 5 s (a monkeypatched clock) it becomes an
    in-memory job.
  - `test_previous_rate_read_from_latest_succeeded_report__ING_032`: planted `run_reports`
    rows: the latest `succeeded` `ingest` or `sync` job's `bytes_read` over `elapsed_s` is
    returned; a `failed` job's report, another kind's, a report missing either key and one with
    `elapsed_s = 0` are passed over; no row gives `None`.
  - `test_moves_pair_one_to_one__ING_040`: two removed and two added with equal hashes pair
    by the tie rule; the work items carry `moved_from` for the ledger details; a move's item
    reuses the stored text and date candidates (no parse is planned and none runs: spy on the
    runner through Task 29's later test, here the item's class is `move` with the old version
    named).
  - `test_ownership_reevaluated_each_sync__ING_012`: a root declared later that now owns a
    file (the first root's include changed) turns the change into a move between roots.
  - `test_mass_removal_guard_per_root__ING_041`: 21 of 40 removed blocks that root's removals
    with `ING_MASS_REMOVAL_BLOCKED`; 19 of 20 does not trip (below the minimum); another
    root's removals go on; `allow_mass_removal` overrides.
  - `test_on_removed_report_lists_only__ING_042`.
  - `test_url_sources_never_removed__ING_043`: a planted `url` source is never in `removed`.
  - `test_user_removed_stays_excluded__ING_044`: `excluded_by_user` until `ingest` names it.
  - `test_stale_processing_acted_on_only_with_reprocess__ING_045__SEC_064`: changing an
    allow-list entry makes every version `stale_processing`; changing a PDF option makes only
    the PDF versions stale (D-114's per-format `options`); `reprocess` plans a re-read of the
    stored original (the live file unread); with neither the original nor a live file of equal
    hash the item is `reprocess_unavailable` and the chunks stay.
  - `test_previously_failed_skipped_unless_retry__ING_046`.
  - `test_skip_record_consulted_only_in_skip_mode__ING_093`: a file whose `ingest_skips` row
    (Task 10) matches its hash and the current rule-set fingerprint is skipped again with no
    parse planned while `ingest.secrets.mode` is `skip`; with another hash, another rule-set
    fingerprint or another mode it is classified as usual.
  - `test_backfill_stores_original_when_switched_on__DAT_053__DAT_073`: through
    `apply_unchanged`, an unchanged current version read by a sync with an equal hash gets its
    original stored and `original_stored` in the ledger; one whose hash differs does not; one
    whose original was `purged` is never stored again.
  - `test_classify_reads_once_and_hashes_outside__ING_030`: a spy on the store sees one read
    transaction for the ledger view and no transaction open while files are hashed.
- [ ] Implement `ingest/sync.py` (`load_ledger`, `classify`, `apply_unchanged`,
  `RATE_KEYS`, `previous_rate`, `dry_run_report`).

### Task 29: The job core

**Requirements:** ING-002, ING-005, ING-006, ING-031, ING-271, ING-272, ING-275, ING-291,
ING-292, ING-293, ING-297, DAT-257. **Suites:** `pipeline`.

A document's failure is recorded with `kind = 'document'` and its canonical URI as the `subject` (the key `IngestRecords.failure_of` reads, and what `resolve_subject` resolves; spec 02, `dead_letters`; CH-073).

**Interfaces:** `ingest_job_handler(services)` returns the `JobHandler` for the kinds `ingest`
and `sync`, and `remove_job_handler()` the one for `document_remove` (choice 16), registered
in `engine/jobkinds.py` `production_kinds()` and exported from `ingest/__init__.py`. The
handler opens the sizing tokenizer (refusing with `ING_TOKENIZER_MISSING`), discovers, calls
`services.picker` once after discover when the corpus has no embedder (ING-006), classifies, commits the `plan:<k>` units, then runs each document through its units (choice 3)
with Tasks 26 and 27, the per-document error rule (choice 15) and the error classes of the
"Error boundaries" table; transient failures are re-queued to the end of the run. After each
document commit it calls `release_originals` for the report's `releasable_versions` and the
vector-file tombstones of STO-115 for the ids the commit unindexed or orphaned. Of
`delta.jobs` it enqueues only the eager jobs after the commit (ING-251 (3)), never `embed`
(choice 1). It creates `ingest/services.py` with `IngestServices` and every seam of choice 6
(`EmbedderPicker`, `IngestEstimator` with `first_run` and `embed_run`, `ConsentGate` with
`request`, `job_gone` and `after_write`, `ConsentRequest` with its `job_id`, `ConsentOutcome`,
`PickResult`, `Estimate`) and `consent_enqueue_args`, their fakes in
`tests/support/ingest_fakes.py`, and a minimal `RunReport` and record step; Task 30 adds the
end-of-run step and the full report, Task 31 the start estimate, neither editing
`services.py`. `tests/support/worker_entry.py` gains `--exit-after-unit <unit>` (the child
exits with `os._exit` right after the unit of that key commits), the fault point of the resume
tests ("Kill and resume tests"), and registers `ingest_job_handler` with services built from
`tests/support/ingest_fakes.py` (`InlineParseRunner`, a fake picker and estimator, a recording
gate; no model is loaded), so a child worker runs a real ingestion job; the test plants an
embedding space and a vector before the run, so the mark of the resume test has a space.

- [ ] **Tests first** (`tests/ingest/test_job.py`):
  - `tests/ingest/test_job_resume.py::test_document_states_and_resume_at_each_state__ING_002__ING_291`
    (`slow`, `process`): a child worker (`worker_entry`) running an ingest job of 12 files exits
    through `--exit-after-unit` after `plan:0`, after `doc:3:acquired`, and after
    `doc:3:indexed`; the test waits out `LAPSE_S` from `tests/support/timing.py` and stops
    every child with `procs.stop`, tree and all, in a `finally`. A second worker resumes; the
    run report holds no second `discover` stage event; at most the document in progress is
    redone, no document commit runs twice (the epoch raises and ledger events are counted),
    every document ends `recorded` once, and after the exit that follows the commit of a
    document whose kept chunk changed its header, the chunk's `reembed_marks` row exists, and
    it still exists after the resumed run (Q-11's exit test; Task 30 adds that the resumed
    run's end writes one `embed` job). Runs on all three systems; this is ING-291's half of
    RDM-111.
  - `test_resume_after_files_changed__ING_002__ING_063`: between the exit and the resume one
    planned file vanishes and one changes; the vanished one is skipped `vanished`, the changed
    one is acquired with its new bytes.
  - `test_unstable_file_requeued_once_then_failed__ING_063`: a file that changes during every
    read is re-queued to the end of the run once, then dead-lettered `ING_FILE_UNSTABLE`; with
    `ingest.retries = 0` it is still re-queued once (the re-queue does not count against
    `ingest.retries`), and a file that also hits a transient read error keeps its full
    `ingest.retries`.
  - `test_only_own_corpus_touched__ING_005`: the same file in two corpora gives two sources and
    two originals; a job of one writes nothing to the other's files.
  - `test_unchanged_sync_parses_and_writes_nothing__ING_031__ING_275__DAT_257`: on a corpus with
    no chunk wanting a vector and no mark, spies show no parse, no model call, no new ledger,
    version or chunk row and no job; only mtimes refresh (the `embed` job an unchanged sync may
    write for work an earlier run left is Task 30's test).
  - `test_failed_change_keeps_old_current_and_dead_letters__ING_271__ING_293`.
  - `test_removed_file_sets_removed_and_propagates__ING_272`.
  - `test_transient_retried_deterministic_not__ING_292`: a locked file (a reader hook raising
    `PermissionError`, and `winerror` 32 on Windows) is retried twice then dead-lettered
    `ING_FILE_UNREADABLE` with address, step, code, message, attempts and time; a parse failure
    is dead-lettered after one attempt; the run goes on.
  - `test_each_document_raises_epoch_once__ING_297`: each document commit's transaction
    raises the epoch exactly once (a spy on `bump_epoch` keyed by transaction), so the commit
    raises equal the documents committed; the record checkpoints' raises are counted apart.
  - `test_no_embed_job_per_document__ING_251`: a run of several documents with wanting chunks
    and a header change enqueues no `embed` job after any commit, while an eager name of
    `delta.jobs` (a test switch added to `tiers.indexing.EAGER_JOBS` through `monkeypatch`) is
    enqueued after its document's commit.
  - `test_worker_error_classes_mapped__ING_292` (`process`, in process: the handler runs
    under P1's `_Runner` with a real lease, as `tests/storage/test_worker.py` does):
    `STO_DB_BUSY` requeues; `STO_DISK_FULL` pauses with `pause_reason = disk`;
    `STO_DB_CORRUPT` halts; `LeaseLost` stops (each raised by a hook at the document commit;
    `STO_DB_BUSY` from a real held write lock).
  - `test_picker_called_after_discover_only_when_unassigned__ING_006`: a fake
    `EmbedderPicker` records its call; it runs once after discover and before any document,
    not at all when the corpus has an embedder, and a raising picker leaves the run
    keyword-only with a notice.
  - `test_consent_answer_maps_to_enqueue_arguments__ING_251__ING_290`: `consent_enqueue_args`
    gives no consent arguments for `approved_told`, `consent_ref` for `approved`,
    `needs_consent`, `wait_for = 'cost'` and the `approval_id` for `pending`, with the
    caller's own notice for a queued job (`TIR_EMBED_QUEUED` from the write step, none from
    ING-290's start) or `OPS_APPROVAL_PENDING` as the notice, and raises for `refused`.
  - `test_unexpected_error_fails_one_document__ING_292`: a parser wrapper raising a
    `KeyError`, `check_document` raising `ValueError` and a guard trigger's `IntegrityError`
    each dead-letter that document with `ING_DOCUMENT_FAILED`, log the type at error with no
    document text, and the run goes on.
  - `test_failure_streak_fails_job_and_new_sync_goes_on__ING_352__ING_292`: ING-352's test. A
    run whose documents fail with `ING_DOCUMENT_FAILED` 25 times in a row after some commits
    ends `failed` with a hint naming `retry_failed`; its marks remain; a new `sync` (a new job)
    writes no new version of a committed document, processes the documents the failed run did
    not reach, and skips the streak's documents `previously_failed`, which a `sync` with
    `retry_failed` processes.
  - `test_post_commit_releases_and_tombstones__ING_270`: a supersession that expires a version
    under `retention_versions` releases its original after the commit; removed chunks' vector
    ids get tombstones (STO-115).
  - `test_move_reuses_stored_text_without_parse__ING_040`: a moved file is committed with no
    parse (spy on the runner) and its date candidates kept.
  - `test_document_remove_job_removes_each_source_as_a_unit__DAT_081`: a `document_remove` job
    removes each selected source in its own unit, marks it removed by the user, and resumes
    after a stop without removing one twice (in process: "Kill and resume tests").
  - `test_missing_tokenizer_refuses_before_any_document__MOD_075`.
- [ ] Implement `ingest/job.py` (plan, units, states, removal), `ingest/services.py` (the
  seams), `tests/support/ingest_fakes.py`, the `worker_entry` option, and register the kinds.

### Task 30: End of run, expiry pass, run report

**Requirements:** ING-001, ING-253, ING-274, ING-294, ING-295, ING-296, SEC-074;
DAT-077's R9-F9 (carry-forward); ING-251 (2)'s end-of-run job, ING-031's clause for it, and the
clauses of TIR-061 and TIR-063 it carries (choice 1). **Suites:** `pipeline`.

**Interfaces:** `ingest/embed_write.py`'s `write_embed_jobs` is spec 04 section 5.3's write step,
choice 1's six steps, through the seams of `ingest/services.py` (Task 29, with
`consent_enqueue_args`), `VectorIndex.count_wanting_or_marked` and `max_mark_seq` and
`ChunkRepo.max_chunk_seq` (Task 36), and the `JobQueue` protocol's `find_present_in` and
`enqueue_in` with the consent fields (Task 10); the other
triggers of the write step (P3 to M4) call the same function. The end of the run in
`ingest/job.py` calls it with `origin = ingestion_handoff`, `mode = eager`, only while
`index.dense` is on and for a run that ends `succeeded`, after the last record checkpoint and
before `finish`; the handler then reads the `record:` details (`unit_details`), builds the
final run report with the step's notices and the rate keys of Task 28 (`bytes_read`,
`elapsed_s`), and returns it in its `JobOutcome`, which P1's runner passes to `finish`
(STO-168).

- [ ] **Tests first** (`tests/ingest/test_report.py`, `test_job_end.py`, `test_expiry.py`),
  with the fakes of `tests/support/ingest_fakes.py`:
  - `test_end_of_run_writes_one_embed_job_per_space__ING_251__TIR_063`: a run of several
    documents with wanting chunks and marks writes exactly one `embed` job for the `active`
    space at its end, and none per document; its parameters hold `fingerprint`, an empty
    `skip` and `bound` equal to `max_chunk_seq()`, `artifact_seq_high`, `max_mark_seq()` and the
    `count` read in one read transaction before the write (a spy sees one read transaction for
    the four); priority `background`, or `normal` with `tiers.t1.embed_priority = normal`
    (TIR-028). None is written when the space has no wanting and no marked chunk; with no space
    (no embedder); with `index.dense` off (and no mark either); while an `embed` job of the
    space is `queued`, `paused` with `consent` or `paused` with `deferred`; when the run ends
    `failed` (the 25-document streak) or `cancelled`, whose marks stay. One is written while the
    only `embed` job of the space is `running`, and while the only one has a `cancel` pending.
    A run resumed after an exit between the end-of-run write and `finish` (in process: the
    write's transaction committed, then a stop, then a second run of the job) writes no second
    job (the fenced re-check). An unchanged sync after a run whose write step wrote nothing
    (the seams unbound) writes the job for the chunks still wanting or marked (ING-031).
  - `test_end_of_run_class_from_wanting_plus_marks__ING_251__TIR_061__TIR_063`: with a fake
    `IngestEstimator.embed_run` timed so that the wanting chunks alone are under 5 minutes:
    `embed_run` receives the count of distinct ids within the bound that want a vector or are
    marked, a chunk both wanting and marked counted once; at most 5 minutes give a `free`,
    `queued` job with its estimate and no consent call; between 5 and 30 minutes a `cpu-heavy`
    job for which the fake `ConsentGate.request` is called once, outside any transaction (a
    spy on the store's `write`), with `operation = embed`, the estimate, `origin =
    ingestion_handoff`, `mode = eager` and a `job_id` that the written job carries. On
    `approved_told` the job is `queued` with its estimate and the run report holds
    `TIR_EMBED_QUEUED` with the estimate, its `basis` and the `pause` hint; on `approved` with a
    `consent_ref` the job is `queued` with that `consent_ref`; on `pending` the job is `paused`
    with `pause_reason = consent`, `wait_for = cost` and the answer's `approval_id`, and the run
    report holds `OPS_APPROVAL_PENDING` with that `approval_id` and the estimate; on `refused`
    no job is written and the marks stay; with no stored timing the estimate's `basis` from the
    fake is the one reported. An estimator that raises, and services with no estimator, write
    no job and add a notice; with no gate a `free` job is written and a `cpu-heavy` one is not,
    with a notice; the run still succeeds.
  - `test_write_step_is_fenced__ING_251`: the write step's transaction runs under the job's
    lease; with the lease taken over before step 4 (a stale generation), no job is written,
    `LeaseLost` is raised, and neither `job_gone` nor `after_write` is called. Planted fault:
    the write opened without the lease.
  - `test_request_decided_in_between_is_settled__ING_251`: after a `pending` job commits,
    `ConsentGate.after_write` is called once with its `job_id` and `approval_id`, outside any
    transaction; a fake answering `denied` that cancels the job leaves it `cancelled` and the
    marks kept; one answering `cleared` that clears the job's `approval_id` leaves it `paused`
    with `consent`; it is not called for `queued` jobs; an `after_write` that raises is logged
    at warning and the run still succeeds (CH-057).
  - `test_present_after_all_writes_none_and_ends_the_request__ING_251`: a fake gate whose
    `request` enqueues a `queued` `embed` job of the space (another writer between steps 3 and
    4) and answers `pending`: the fenced write writes no second job, `job_gone` is called once
    with the answer's `approval_id` after the transaction, and the run report holds no
    `OPS_APPROVAL_PENDING`; the same with the fake's request backed by a real pending approval
    (`SqliteRegistry.record_pending_approval`, and a fake `job_gone` calling
    `storage.approvals.fail`) leaves it `failed` with reason `job_gone`; a `job_gone` that
    raises is logged at warning and the run still succeeds.
  - `test_resumed_run_writes_the_end_of_run_job_after_a_kill__ING_251__TIR_063` (`slow`,
    `process`; Q-11's exit test, "Kill and resume tests"): a child worker exits after the
    commit of a document whose kept chunk changed its header; the resumed run's end finds the
    mark and writes one `embed` job for the space.
  - `test_with_and_without_vector_counts_in_report__ING_253`: the run report gives, from
    `coverage` (STO-105), the chunks with and without a vector and the marked chunks of the
    space (`corpus_info` shows them in P3, `status` with its `sync` hint in P5).
  - `test_run_report_fields__ING_294`: every field ING-294 lists is present (zero where
    nothing applies); findings per rule; a PDF with no text layer is named with the sentence
    that the OCR extra would read it (DAT-122).
  - `test_stage_events_per_batch__ING_295`: a batch is one `record:<b>` checkpoint of 50
    documents; its detail holds each document's start and end for the nine stages with MST-110's
    fields; the final report, built from `unit_details` before `finish`, holds per-batch
    aggregates (count, total, maximum per stage) for every batch and per-document spans for
    only the last 20 batches (monkeypatched batch size, so the test stays small); a document
    whose `acquire` and `parse` ran in an earlier run of the job (in process, as Task 10's
    resume) has no span for them in its batch's detail or aggregates; each batch event is also
    logged at debug, one record per event, on the ingestion job's logger
    (`retrellysrag.ingest.job`), counted with `caplog`.
  - `test_parse_ends_before_scan_in_every_document__ING_001`: ING-295's source for ING-001: in
    every document's spans, `parse` ends before `scan` starts and no store write of the
    document precedes the end of `scan`, read from a finished run's report (at most 20
    batches) and from a job paused at a checkpoint (`control = pause`) through `unit_detail`.
  - `test_log_levels_and_no_text_in_logs__ING_296`: skips and dead letters at warning with
    path and reason; counts and duration at info; a fixture whose text holds a unique marker
    and a secret leaves neither in any captured record.
  - `test_report_mode_warns_once_per_run__SEC_074`.
  - `test_touched_sources_expired_at_end_of_run__ING_274`: sources the run visited, unchanged
    ones included, are evaluated.
  - `test_full_pass_when_over_a_day__ING_274`.
  - `test_expiry_job_reschedules_and_hook_enqueues_when_due__ING_274`: the pass's successor is
    written through `enqueue_in` with `not_before` one day later in the pass's transaction; the
    hook on `on_acquire` enqueues `expiry_pass` once when due and not when one is queued; an
    `STO_DB_BUSY` in the hook (a real held write lock) is logged and skipped; a queued pass
    with a future `not_before` lets the worker reach its idle exit (counted in passes, not
    seconds).
  - `test_expiry_pass_releases_after_crash_between_commit_and_release__DAT_077` (R9-F9, `slow`,
    `process`; Q-9's exit test): a child worker exits (`--exit-after-unit`) after an expiry
    commit and before the release; the next ingestion run, which does not change that source,
    releases its original (`original_state = purged`, an `original_purged` event).
- [ ] Implement `ingest/report.py`, `ingest/expiry.py`, `ingest/embed_write.py`, the end-of-run
  call in `ingest/job.py`, and the `expiry_pass` kind.

### Task 31: Operations

**Requirements:** ING-024, ING-290, ING-310, DAT-081, SEC-322. **Suites:** `pipeline`,
`config` (the `ingest.sources` write).

**Interfaces:** `ingest_start` and `sync_start` as in "Interfaces", following choice 18: the
stat walk with its budget, the estimate from `previous_rate` (Task 28) or
`IngestEstimator.first_run`, and for a `cpu-heavy` run the consent of ING-290 through
`ConsentGate` and `consent_enqueue_args` (Task 29), the job written through `enqueue_in`.

- [ ] **Tests first** (`tests/ingest/test_ops.py`):
  - `test_ingest_declares_roots_and_returns_job__ING_024`: a folder path becomes a remembered
    root (`remember=True`) with a default name, written to `ingest.sources` through the
    configuration service's corpus-layer write, which runs the CFG-103 check (P3 adds `ingest`
    to the writer matrix, phase map 5.1); an explicit unsupported file returns
    `ING_UNSUPPORTED_FORMAT`, an oversize one `ING_FILE_TOO_LARGE`; `ING_SOURCE_INVALID` and
    `ING_ROOT_NAME_FIXED` from their causes; `dry_run` returns Task 28's report.
  - `test_sync_options_pass_through__ING_024`: `roots`, `reprocess`, `retry_failed`,
    `allow_mass_removal`, `defer` reach the job parameters.
  - `test_path_inside_data_home_refused__ING_017`: an `ingest` call naming a path inside the
    data home or a corpus directory, and a `file` root declared there, are refused with
    `ING_SOURCE_INVALID` before any job is written (paths compared after resolution).
  - `test_cost_class_and_deferred_start__ING_290`: choice 18's estimate. With no previous run
    report a fake `IngestEstimator.first_run` over 5 minutes gives a `cpu-heavy` job and the
    result states the estimate; under it, `free`; the fake receives the bytes of the files a
    stat-only discovery finds to read; a second run uses `previous_rate` (a planted report)
    and calls no estimator; `defer` starts the job `paused` with `pause_reason = deferred`
    (Task 10's start), and `resume` queues it; a raising estimator gives the fallback of the
    error-boundary table.
  - `test_cpu_heavy_run_asks_before_its_job_is_written__ING_290`: ING-290's consent test, with
    the fake `ConsentGate`: a first run estimated at 10 minutes asks once (`origin =
    user_call`, `mode = one_off`, the estimate, the `job_id` fixed before the call, no
    transaction open during it); answered `approved_told` its job is `queued` with the
    estimate stated, no `consent_ref` and no `TIR_EMBED_QUEUED` notice; answered an elicited
    `approved` it carries the answer's `consent_ref`; with `defer` it is `paused` with `deferred`; one estimated at 2
    hours answered `pending` returns the job ID of a job `paused` with `consent`, `wait_for =
    cost` and the request's `approval_id`, and the result carries `OPS_APPROVAL_PENDING`;
    `after_write` is called once for it; a refusal writes no job and returns
    `OPS_CONSENT_DECLINED`; a `free` run makes no request; `origin = "system"` is passed on.
    With no gate a `cpu-heavy` run is written `paused` with `deferred` and a notice.
  - `test_start_walk_stops_at_its_budget__ING_290`: with a monkeypatched clock that passes the
    2 s budget after the third directory, the walk stops, the result says the estimate is
    partial, a later run's estimate scales the bytes seen by the ledger's file count, and a
    first run's job is `cpu-heavy` with its lower-bound estimate stated; with the clock under
    the budget the walk finishes and the estimate is not partial.
  - `test_nothing_syncs_in_background__ING_310`: an AST scan of `src/` finds a `sync` job
    enqueued only by `ingest/ops.py`'s `sync_start`, which the scan must find (so the test
    fails if the caller is renamed away), and no job handler or lease hook enqueues it; its
    known limits listed in its docstring with a planted-file test each.
  - `test_document_remove_selectors_and_dry_run_paging__SEC_322__DAT_081`: each selector form
    removes its sources and marks them removed by the user; none, two, or a pattern that does
    not compile give `ING_SELECTOR_INVALID`; no match gives `ING_NO_MATCH`; a dry run pages
    with a cursor and lists `ingested_at`; a real call returns the first `limit` rows, the
    full count and the `job_id` of a `document_remove` job (Task 29's handler).
- [ ] Implement `ingest/ops.py` (`previous_rate` imported from `ingest/sync.py`); export the
  operations from `ingest/__init__.py`.

### Task 32: `document_list` and `staleness_check`

**Requirements:** ING-311, ING-350. **Suites:** `pipeline`. `CorpusHandle` comes from
`ingest/formats.py` (Task 15).

- [ ] **Tests first** (`tests/ingest/test_listing.py`, `test_staleness.py`):
  - `test_every_filter_and_sort__ING_350`: each filter and sort key of spec 03 section 18;
    `failed` rows carry dead-letter fields; `ING_FILTER_INVALID` for both causes.
  - `test_keyset_cursor_no_repeat_no_skip__ING_350`: rows inserted and removed between pages
    (before and after the cursor) never repeat or skip a row that exists throughout.
  - `test_staleness_counts_and_writes_nothing__ING_311`: `changed_probably`, `missing`, `new`,
    `unavailable_roots`; the database bytes unchanged; no hash (spy on `hashlib`), parse or
    job.
  - `test_staleness_stops_at_budget__ING_311`: a monkeypatched clock that passes the budget
    after N stats reports the rest `unchecked`.
- [ ] Implement `ingest/listing.py` and `ingest/staleness.py`.

### Task 33: `retrellys secrets test` and STO-348's scan

**Requirements:** PLG-269, STO-348. **Suites:** `interfaces`, `storage-core`.

- [ ] **Tests first:**
  - `tests/cli/test_secrets_test.py::test_prints_rule_line_and_masked_text_only__PLG_269`: a file
    with two built secrets; the output holds each rule id, line and masked line and no secret
    character; "secrets found" printed; with none found the output never says "no secrets";
    no corpus directory is created or opened (the data home stays empty).
  - `tests/storage/test_authorizer_scan.py::test_only_write_watch_calls_set_authorizer__STO_348`:
    an AST scan of `src/` finds `set_authorizer` only inside `_WriteWatch`; a planted
    `set_authorizer(None)` in a scratch copy fails it; known limits (a `getattr` call) listed in
    its docstring with a test each.
- [ ] Implement `cli/secrets.py` and its parser entry.

### Task 34: Every format through the job; phase completion

**Requirements:** MST-007, ING-330, ING-334; DAT-003's producer clause (carry-forward).
**Suites:** all.

- [ ] **Tests first** (`tests/ingest/test_end_to_end.py`, `slow`), over
  `tests/support/fixture_corpus.py` (one file per base format of ING-117 from the builders, plus
  a mixed-case and decomposed-name subtree):
  - `test_every_base_format_ingested_through_the_job__MST_007`: one `ingest` job through the
    real `ParsePool`; every file gives a `current` version with chunks and keyword rows;
    tables give summaries; code gives `symbol_path`; the run report counts each parser.
  - `test_known_limits_hold__ING_330__ING_334`: Word, PowerPoint, Excel, EPUB and HTML chunks
    have null pages; a PDF table is paragraphs; notebook outputs absent by default.
  - `test_supplied_metadata_never_null__DAT_003`: for every fixture that supplies a title,
    author or date, the stored value or candidate is not null.
  - `test_fixture_tree_moved_between_roots_keeps_identifiers__ING_019`.
- [ ] Reviewed as U28 before the phase close.
- [ ] Run the completion checks below and write the phase report
  `docs/plans/reports/m1-p2-completion.md`.

## Requirement map

One row per requirement: the task that implements it and the test that verifies it (paths
under `tests/`). The test names are the ones the tasks give; a task that renames one updates
this row in its report.

| ID | Task | Test |
|---|---|---|
| DAT-030 | 26 | `ingest/test_acquire.py::test_not_stored_still_records_hash_and_origin__DAT_052__DAT_030` |
| DAT-031 | 26 | `ingest/test_origin.py::test_lookup_failure_null_counted_logged_debug__DAT_031__DAT_280` |
| DAT-032 | 26 | `ingest/test_origin.py::test_origin_fields_per_platform__ING_061__DAT_032` |
| DAT-033 | 26 | `ingest/test_origin.py::test_non_url_host_value_stored_as_read__DAT_033` |
| DAT-036 | 26 | `ingest/test_origin.py::test_userinfo_removed_and_query_redacted__DAT_036` |
| DAT-037 | 26 | `ingest/test_origin.py::test_new_origin_only_when_a_field_differs__DAT_037` |
| DAT-050 | 26 | `ingest/test_acquire.py::test_one_read_hashes_while_copying__ING_060__DAT_050__DAT_051` |
| DAT-051 | 26 | `ingest/test_acquire.py::test_one_read_hashes_while_copying__ING_060__DAT_050__DAT_051` |
| DAT-052 | 26 | `ingest/test_acquire.py::test_not_stored_still_records_hash_and_origin__DAT_052__DAT_030` |
| DAT-053 | 28 | `ingest/test_sync.py::test_backfill_stores_original_when_switched_on__DAT_053__DAT_073` |
| DAT-054 | 26 | `ingest/test_acquire.py::test_source_and_copy_errors_keep_their_class__ING_292__DAT_054` |
| DAT-059 | 27 | `ingest/test_document.py::test_report_and_mask_flag_original_byte_for_byte__ING_092__MST_125__DAT_059` |
| DAT-060 | 27 | `ingest/test_document.py::test_findings_stored_without_value__ING_094__SEC_072__SEC_073__DAT_060` |
| DAT-070 | 27 | `ingest/test_document.py::test_changed_supersedes_and_history_searchable__ING_270__ING_273__DAT_070` |
| DAT-081 | 31 | `ingest/test_ops.py::test_document_remove_selectors_and_dry_run_paging__SEC_322__DAT_081` |
| DAT-082 | 27 | `ingest/test_document.py::test_reappearing_file_reuses_retained_version__DAT_082` |
| DAT-090 | 25 | `ingest/test_metadata.py::test_every_candidate_stored_with_fields_no_winner__ING_160__DAT_090` |
| DAT-091 | 25 | `ingest/test_metadata.py::test_kind_outside_table_refused__DAT_091` |
| DAT-092 | 27 | `ingest/test_document.py::test_reextraction_adds_date_rows__DAT_092` |
| DAT-100 | 15 | `ingest/test_assemble.py::test_offsets_are_code_points__DAT_100` |
| DAT-101 | 15 | `ingest/test_assemble.py::test_lines_one_based_inclusive_with_only_newline__DAT_101` |
| DAT-102 | 17 | `ingest/parsers/test_pdf.py::test_pages_one_based_with_labels__DAT_102` |
| DAT-103 | 22 | `ingest/test_codechunk.py::test_code_chunk_fields_and_ranges__ING_242__DAT_103` |
| DAT-104 | 27 | `ingest/test_document.py::test_line_count_cases_through_ingestion__DAT_104` |
| DAT-120 | 18 | `ingest/parsers/test_office.py::test_docx_headings_lists_tables_and_no_pages__DAT_120` |
| DAT-121 | 18 | `ingest/parsers/test_office.py::test_pptx_slide_title_shapes_notes_and_native_ids__DAT_121` |
| DAT-122 | 17 | `ingest/parsers/test_pdf.py::test_no_text_and_partial_status__ING_153__DAT_122` |
| DAT-123 | 17 | `ingest/parsers/test_pdf.py::test_font_size_headings_without_outline__ING_114__DAT_123` |
| DAT-124 | 15 | `ingest/test_assemble.py::test_converted_format_lines_refer_to_extracted_text__DAT_124` |
| DAT-126 | 20 | `ingest/parsers/test_text_formats.py::test_text_formats_keep_file_text_and_lines__ING_111__DAT_126` |
| DAT-148 | 23 | `ingest/test_tables.py::test_summary_support_links_every_row_group__DAT_148` |
| DAT-257 | 29 | `ingest/test_job.py::test_unchanged_sync_parses_and_writes_nothing__ING_031__ING_275__DAT_257` |
| ING-001 | 30 | `ingest/test_report.py::test_parse_ends_before_scan_in_every_document__ING_001` |
| ING-002 | 29 | `ingest/test_job_resume.py::test_document_states_and_resume_at_each_state__ING_002__ING_291` |
| ING-003 | 27 | `ingest/test_document.py::test_document_commits_in_one_transaction__ING_003` |
| ING-005 | 29 | `ingest/test_job.py::test_only_own_corpus_touched__ING_005` |
| ING-006 | 29 | `ingest/test_job.py::test_picker_called_after_discover_only_when_unassigned__ING_006` |
| ING-010 | 14 | `ingest/test_discover.py::test_include_exclude_and_excluded_dirs_not_descended__ING_010` |
| ING-011 | 12 | `ingest/test_roots.py::test_folder_and_file_uris_survive_a_move__ING_011` |
| ING-012 | 12 | `ingest/test_roots.py::test_first_declared_root_owns_overlap_and_tags_merge__ING_012` |
| ING-013 | 14 | `ingest/test_discover.py::test_unavailable_root_and_missing_file_root_change_nothing__ING_013` |
| ING-014 | 12 | `ingest/test_roots.py::test_rename_of_root_with_sources_refused__ING_014` |
| ING-015 | 14 | `ingest/test_discover.py::test_folder_in_work_tree_honours_gitignore__ING_015` |
| ING-016 | 14 | `ingest/test_discover.py::test_retrellysignore_applies_below_its_folder__ING_016` |
| ING-017 | 14 | `ingest/test_discover.py::test_data_home_and_corpus_dirs_never_walked__ING_017` |
| ING-018 | 11 | `ingest/test_ignore.py::test_gitignore_documentation_examples__ING_018` |
| ING-019 | 12 | `ingest/test_roots.py::test_nfc_and_case_rule_in_identity__ING_011__ING_019` |
| ING-020 | 14 | `ingest/test_discover.py::test_oversize_file_skipped_too_large__ING_020` |
| ING-021 | 14 | `ingest/test_formats.py::test_content_wins_over_extension__ING_021` |
| ING-022 | 14 | `ingest/test_discover.py::test_skip_reasons_and_list_cap__ING_022` |
| ING-023 | 14 | `ingest/test_formats.py::test_unknown_text_ingested_as_plain_text__ING_023` |
| ING-024 | 31 | `ingest/test_ops.py::test_ingest_declares_roots_and_returns_job__ING_024` |
| ING-030 | 28 | `ingest/test_sync.py::test_classes_by_hash_not_mtime__ING_030` |
| ING-031 | 29 | `ingest/test_job.py::test_unchanged_sync_parses_and_writes_nothing__ING_031__ING_275__DAT_257` |
| ING-032 | 28 | `ingest/test_sync.py::test_dry_run_writes_nothing__ING_032` |
| ING-033 | 28 | `ingest/test_sync.py::test_touched_file_updates_mtime_only__ING_033` |
| ING-040 | 28 | `ingest/test_sync.py::test_moves_pair_one_to_one__ING_040` |
| ING-041 | 28 | `ingest/test_sync.py::test_mass_removal_guard_per_root__ING_041` |
| ING-042 | 28 | `ingest/test_sync.py::test_on_removed_report_lists_only__ING_042` |
| ING-043 | 28 | `ingest/test_sync.py::test_url_sources_never_removed__ING_043` |
| ING-044 | 28 | `ingest/test_sync.py::test_user_removed_stays_excluded__ING_044` |
| ING-045 | 28 | `ingest/test_sync.py::test_stale_processing_acted_on_only_with_reprocess__ING_045__SEC_064` |
| ING-046 | 28 | `ingest/test_sync.py::test_previously_failed_skipped_unless_retry__ING_046` |
| ING-060 | 26 | `ingest/test_acquire.py::test_one_read_hashes_while_copying__ING_060__DAT_050__DAT_051` |
| ING-061 | 26 | `ingest/test_origin.py::test_origin_fields_per_platform__ING_061__DAT_032` |
| ING-063 | 26 | `ingest/test_acquire.py::test_change_during_read_raises_unstable__ING_063` |
| ING-090 | 27 | `ingest/test_document.py::test_secret_masked_in_every_stored_string__ING_090__MST_124__SEC_071` |
| ING-091 | 4 | `security/test_secrets.py::test_mask_keeps_length_offsets_and_newlines__SEC_070__ING_091` |
| ING-092 | 27 | `ingest/test_document.py::test_report_and_mask_flag_original_byte_for_byte__ING_092__MST_125__DAT_059` |
| ING-093 | 27 | `ingest/test_document.py::test_skip_mode_keeps_previous_current_and_records_skip__ING_093__SEC_074` |
| ING-094 | 27 | `ingest/test_document.py::test_nothing_stored_before_scan__ING_094__ING_001` |
| ING-095 | 27 | `ingest/test_document.py::test_hidden_content_affects_chunk_flag__ING_095` |
| ING-100 | 15 | `ingest/parsers/test_registry.py::test_registry_covers_every_format_id__ING_100` |
| ING-101 | 15 | `ingest/parsers/test_registry.py::test_parser_protocol_returns_only_own_types__ING_101` |
| ING-102 | 15 | `ingest/parsers/test_registry.py::test_pinned_parser_and_entry_point_extra__ING_102` |
| ING-103 | 16 | `ingest/test_parse_pool.py::test_child_gets_scrubbed_environment__ING_103__SEC_090` |
| ING-104 | 15 | `ingest/test_decode.py::test_decoding_bom_utf8_then_charset_normalizer__ING_104` |
| ING-105 | 15 | `ingest/parsers/test_registry.py::test_same_bytes_same_result__ING_105` |
| ING-110 | 15 | `ingest/test_assemble.py::test_blocks_joined_by_blank_line_lists_and_rows_by_newline__ING_110` |
| ING-111 | 20 | `ingest/parsers/test_text_formats.py::test_text_formats_keep_file_text_and_lines__ING_111__DAT_126` |
| ING-112 | 18 | `ingest/parsers/test_office.py::test_table_and_figure_ids_in_reading_order__ING_112` |
| ING-113 | 22 | `ingest/parsers/test_code.py::test_code_byte_offsets_survive_bom_and_crlf__ING_113` |
| ING-114 | 17 | `ingest/parsers/test_pdf.py::test_paragraph_join_hyphenation_and_running_headers__ING_114` |
| ING-115 | 17 | `ingest/parsers/test_pdf.py::test_page_without_text_layer_detected__ING_115` |
| ING-116 | 14 | `ingest/test_formats.py::test_legacy_office_never_parsed__ING_116` |
| ING-117 | 14 | `ingest/test_formats.py::test_extension_table_matches_spec__ING_117` |
| ING-121 | 5 | `tools/test_supply_chain.py::test_parser_packages_pass_licence_scan__ING_121` |
| ING-122 | 5 | `tools/test_supply_chain.py::test_policy_lists_match_the_specs__SEC_301__ING_122__TIR_282__SEC_302` |
| ING-130 | 27 | `ingest/test_document.py::test_toggles_in_fingerprint_and_missing_extra_notice__ING_130__ING_132__MST_126` |
| ING-131 | 23 | `ingest/test_tables.py::test_tables_off_reads_as_paragraphs__ING_131` |
| ING-132 | 27 | `ingest/test_document.py::test_toggles_in_fingerprint_and_missing_extra_notice__ING_130__ING_132__MST_126` |
| ING-140 | 23 | `ingest/test_tables.py::test_cell_grid_kept_as_structure__ING_140` |
| ING-141 | 23 | `ingest/test_tables.py::test_row_serialization_pipe_and_wide__ING_141` |
| ING-142 | 23 | `ingest/test_tables.py::test_row_groups_pack_and_header_as_index_header__ING_142` |
| ING-143 | 23 | `ingest/test_tables.py::test_oversize_row_split_flagged__ING_143` |
| ING-144 | 23 | `ingest/test_tables.py::test_summary_text_fixed_and_deterministic__ING_144__MST_066` |
| ING-145 | 27 | `ingest/test_document.py::test_summary_handed_off_as_artifact__ING_145` |
| ING-146 | 17 | `ingest/parsers/test_pdf.py::test_pdf_tables_are_paragraphs__ING_146` |
| ING-147 | 18 | `ingest/parsers/test_office.py::test_xlsx_sheet_without_named_table_is_one_table__ING_147` |
| ING-153 | 17 | `ingest/parsers/test_pdf.py::test_no_text_and_partial_status__ING_153__DAT_122` |
| ING-160 | 25 | `ingest/test_metadata.py::test_every_candidate_stored_with_fields_no_winner__ING_160__DAT_090` |
| ING-161 | 25 | `ingest/test_metadata.py::test_implausible_dates_get_low_confidence__ING_161` |
| ING-170 | 25 | `ingest/test_metadata.py::test_title_order_and_unusable_values__ING_170` |
| ING-172 | 25 | `ingest/test_metadata.py::test_language_rule_thresholds__ING_172` |
| ING-181 | 25 | `ingest/test_metadata.py::test_scope_hint_sources_strongest_wins__ING_181__MST_202` |
| ING-183 | 25 | `ingest/test_metadata.py::test_tags_normalized_capped_and_merged__ING_183` |
| ING-184 | 27 | `ingest/test_document.py::test_author_title_language_properties_on_version__ING_184` |
| ING-200 | 24 | `ingest/test_chunker.py::test_fixture_boundaries_match_expected__ING_200` |
| ING-201 | 24 | `ingest/test_chunker.py::test_editing_one_section_changes_only_its_chunks__ING_201` |
| ING-202 | 24 | `ingest/test_chunker.py::test_no_chunk_over_maximum_except_indivisible__ING_202` |
| ING-203 | 24 | `ingest/test_chunker.py::test_heading_path_not_in_text_heading_line_kept__ING_203` |
| ING-204 | 35 | `config/test_keys_ingest.py::test_chunk_size_bounds_and_cross_key_rule__ING_204` |
| ING-207 | 24 | `ingest/test_chunker.py::test_chunker_version_hashes_settings__ING_207` |
| ING-208 | 27 | `ingest/test_document.py::test_chunker_version_change_marks_stale_only__ING_208` |
| ING-240 | 22 | `ingest/test_codechunk.py::test_definitions_fitting_maximum_never_split__ING_240` |
| ING-241 | 22 | `ingest/test_codechunk.py::test_split_definition_pieces_carry_signature_header__ING_241` |
| ING-242 | 22 | `ingest/test_codechunk.py::test_code_chunk_fields_and_ranges__ING_242__DAT_103` |
| ING-243 | 22 | `ingest/test_codechunk.py::test_fallback_for_error_heavy_and_unknown__ING_243` |
| ING-244 | 22 | `ingest/test_codechunk.py::test_code_heading_path_empty__ING_244` |
| ING-245 | 22 | `ingest/test_codechunk.py::test_minified_file_skipped_generated__ING_245` |
| ING-246 | 22 | `ingest/test_codechunk.py::test_missing_grammar_falls_back_with_notice__ING_246` |
| ING-250 | 27 | `ingest/test_handoff.py::test_handoff_lists_added_removed_and_header_changes__ING_250__ING_252__ING_254` |
| ING-251 | 27 | `ingest/test_document.py::test_reembed_marked_in_the_document_transaction__ING_251__TIR_063` |
| ING-252 | 27 | `ingest/test_handoff.py::test_handoff_lists_added_removed_and_header_changes__ING_250__ING_252__ING_254` |
| ING-253 | 30 | `ingest/test_job_end.py::test_with_and_without_vector_counts_in_report__ING_253` |
| ING-254 | 27 | `ingest/test_handoff.py::test_handoff_lists_added_removed_and_header_changes__ING_250__ING_252__ING_254` |
| ING-270 | 27 | `ingest/test_document.py::test_changed_supersedes_and_history_searchable__ING_270__ING_273__DAT_070` |
| ING-271 | 29 | `ingest/test_job.py::test_failed_change_keeps_old_current_and_dead_letters__ING_271__ING_293` |
| ING-272 | 29 | `ingest/test_job.py::test_removed_file_sets_removed_and_propagates__ING_272` |
| ING-273 | 27 | `ingest/test_document.py::test_changed_supersedes_and_history_searchable__ING_270__ING_273__DAT_070` |
| ING-274 | 30 | `ingest/test_expiry.py::test_touched_sources_expired_at_end_of_run__ING_274` |
| ING-275 | 29 | `ingest/test_job.py::test_unchanged_sync_parses_and_writes_nothing__ING_031__ING_275__DAT_257` |
| ING-290 | 31 | `ingest/test_ops.py::test_cost_class_and_deferred_start__ING_290` |
| ING-291 | 29 | `ingest/test_job_resume.py::test_document_states_and_resume_at_each_state__ING_002__ING_291` |
| ING-292 | 29 | `ingest/test_job.py::test_transient_retried_deterministic_not__ING_292` |
| ING-293 | 29 | `ingest/test_job.py::test_failed_change_keeps_old_current_and_dead_letters__ING_271__ING_293` |
| ING-294 | 30 | `ingest/test_report.py::test_run_report_fields__ING_294` |
| ING-295 | 30 | `ingest/test_report.py::test_stage_events_per_batch__ING_295` |
| ING-296 | 30 | `ingest/test_report.py::test_log_levels_and_no_text_in_logs__ING_296` |
| ING-297 | 29 | `ingest/test_job.py::test_each_document_raises_epoch_once__ING_297` |
| ING-310 | 31 | `ingest/test_ops.py::test_nothing_syncs_in_background__ING_310` |
| ING-311 | 32 | `ingest/test_staleness.py::test_staleness_counts_and_writes_nothing__ING_311` |
| ING-330 | 34 | `ingest/test_end_to_end.py::test_known_limits_hold__ING_330__ING_334` |
| ING-331 | 17 | `ingest/parsers/test_pdf.py::test_known_limits_no_outline_and_no_scan__ING_331` |
| ING-333 | 18 | `ingest/parsers/test_office.py::test_footnotes_text_boxes_comments_absent__ING_333` |
| ING-334 | 34 | `ingest/test_end_to_end.py::test_known_limits_hold__ING_330__ING_334` |
| ING-350 | 32 | `ingest/test_listing.py::test_every_filter_and_sort__ING_350` |
| ING-352 | 9 | `ingest/test_codes.py::test_every_ingest_code_has_message_retryable_hint__ING_352` |
| MOD-075 | 13 | `models/test_sizing.py::test_creation_without_tokenizer_file_fixes_chars4__MOD_075` |
| MST-007 | 34 | `ingest/test_end_to_end.py::test_every_base_format_ingested_through_the_job__MST_007` |
| MST-066 | 23 | `ingest/test_tables.py::test_summary_text_fixed_and_deterministic__ING_144__MST_066` |
| MST-124 | 27 | `ingest/test_document.py::test_secret_masked_in_every_stored_string__ING_090__MST_124__SEC_071` |
| MST-125 | 27 | `ingest/test_document.py::test_report_and_mask_flag_original_byte_for_byte__ING_092__MST_125__DAT_059` |
| MST-126 | 27 | `ingest/test_document.py::test_toggles_in_fingerprint_and_missing_extra_notice__ING_130__ING_132__MST_126` |
| MST-127 | 13 | `models/test_sizing.py::test_fact_written_once_at_creation__MST_127` |
| MST-202 | 25 | `ingest/test_metadata.py::test_scope_hint_sources_strongest_wins__ING_181__MST_202` |
| PLG-269 | 33 | `cli/test_secrets_test.py::test_prints_rule_line_and_masked_text_only__PLG_269` |
| SEC-040 | 6 | `security/test_injection.py::test_verdict_one_strong_or_two_weak_rules__SEC_040` |
| SEC-041 | 27 | `ingest/test_document.py::test_injection_flag_never_alters_and_allow_paths__SEC_041__SEC_044` |
| SEC-043 | 6 | `security/test_injection.py::test_llm_excluded_reads_the_flag_and_the_switch__SEC_043` |
| SEC-044 | 27 | `ingest/test_document.py::test_injection_flag_never_alters_and_allow_paths__SEC_041__SEC_044` |
| SEC-045 | 6 | `security/test_injection.py::test_each_rule_has_a_match_and_a_near_miss__SEC_045` |
| SEC-060 | 4 | `security/test_secrets.py::test_each_rule_matches_its_fixture_and_not_its_near_miss__SEC_060` |
| SEC-061 | 4 | `security/test_secrets.py::test_exclusions_and_placeholders_are_never_findings__SEC_061` |
| SEC-063 | 4 | `security/test_secrets.py::test_allowlist_entry_drops_finding_only_when_every_key_matches__SEC_063` |
| SEC-064 | 28 | `ingest/test_sync.py::test_stale_processing_acted_on_only_with_reprocess__ING_045__SEC_064` |
| SEC-065 | 4 | `security/test_secrets.py::test_patterns_have_no_nested_quantifier__SEC_065` |
| SEC-066 | 4 | `security/test_secrets.py::test_report_wording_says_found_never_none__SEC_066` |
| SEC-070 | 4 | `security/test_secrets.py::test_mask_keeps_length_offsets_and_newlines__SEC_070__ING_091` |
| SEC-071 | 27 | `ingest/test_document.py::test_secret_masked_in_every_stored_string__ING_090__MST_124__SEC_071` |
| SEC-072 | 27 | `ingest/test_document.py::test_findings_stored_without_value__ING_094__SEC_072__SEC_073__DAT_060` |
| SEC-073 | 27 | `ingest/test_document.py::test_findings_stored_without_value__ING_094__SEC_072__SEC_073__DAT_060` |
| SEC-074 | 30 | `ingest/test_report.py::test_report_mode_warns_once_per_run__SEC_074` |
| SEC-080 | 4 | `security/test_secrets.py::test_mask_text_always_masks__SEC_080` |
| SEC-082 | 7 | `security/test_redact.py::test_registered_key_absent_from_message_exception_and_repr__SEC_082` |
| SEC-083 | 7 | `security/test_redact.py::test_redact_url_masks_named_parameters_and_userinfo__SEC_083` |
| SEC-090 | 8 | `security/test_subproc.py::test_scrubbed_env_keeps_only_allowed_names__SEC_090` |
| SEC-091 | 19 | `ingest/parsers/test_xml.py::test_billion_laughs_and_external_entity_inert__SEC_091` |
| SEC-092 | 8 | `security/test_zipcheck.py::test_archive_limits_and_member_names__SEC_092` |
| SEC-093 | 8 | `security/test_gitcmd.py::test_hostile_configuration_runs_no_script__SEC_093` |
| SEC-322 | 31 | `ingest/test_ops.py::test_document_remove_selectors_and_dry_run_paging__SEC_322__DAT_081` |
| STO-348 | 33 | `storage/test_authorizer_scan.py::test_only_write_watch_calls_set_authorizer__STO_348` |

Carried clauses (phase map sections 3, 5 and 5.1): DAT-003's producer clause (17 to 21; whole
in 34), DAT-077's R9-F9 (30), DAT-280's logging clause (26), DAT-073's backfill event (28),
TIR-025's and STO-093's mark (36, 27), the mark deletions and reads of STO-102, STO-103, STO-107
and STO-109 and STO-105's marked count (36),
STO-160, STO-162, STO-167 and STO-168's M1 parts (10), the P2 clauses of TIR-026, TIR-061 and
TIR-063 (27, 30), SEC-301's bundled-library clause (5).

## Completion checks

P2 is complete when all of these hold (the `close-phase` skill runs them):

1. `uv run python tools/trace_check.py --milestone M1 --phase P2 --phase-map
   docs/plans/2026-11-29-m1-phases.md` reports 0 untested; every row of the requirement map has
   a passing test that names its ID; each carried clause has its named test.
2. `tests/docs/test_roadmap_rules.py::test_phase_plans_map_exactly_their_phase_ids__RDM_203` and
   `::test_complete_phase_plans_name_real_tests__RDM_203` pass with this plan's status set to
   complete (every map row names a collectable, unskipped test carrying its ID).
3. `uv run pytest`, `uv run pytest --serial` and `uv run --isolated --python 3.12 pytest` pass;
   `uv run ruff check` and `uv run ruff format --check` are clean; `tools/spec_check.py` and
   `tools/doc_check.py` pass.
4. CI is green on Windows, macOS and Linux, 3.12 and 3.13, on the closing commit; ING-291's
   resume test and Task 34's end-to-end test ran on all three.
5. The test budget holds (`tools/test_budget.py`: no unmarked test over 2 s; the parallel run
   within RDM-224's bound).
6. The four supply-chain scripts pass; every new package has a register entry and its licence
   scanned.
7. Every review unit's findings are audited; every deferral has an ID, a milestone and an exit
   test; the kickoff's "Deferred findings" list is empty for P2.
8. The phase map's section 5.1 rows this plan added (Task 1) name their phase and test; each
   5.1 clause given to P2 (TIR-025's and STO-093's mark, the mark deletions and reads of STO-102 to STO-109,
   STO-105's marked count, STO-160's consent fields) has its
   named test, and each clause this plan leaves to P3, P4 or P5 ("Carry-forward") has a 5.1 row
   or is under an ID of that phase.

## Open points

None. The next open point is numbered 3.
