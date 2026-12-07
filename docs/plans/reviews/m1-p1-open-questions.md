# Open questions: M1 P1 close

| | |
|---|---|
| Date | 2026-12-06 |
| Scope | M1 P1 close (Storage and records), `sweep-open-questions` sections 1 and 2, with proposed outcomes |
| Status | Draft inventory. Every Outcome below is **proposed**; nothing has been carried, settled or asked yet |
| Next CH | CH-015 (CH-014 holds the P1 lessons) |

**Sources read.** `uv run python tools/doc_check.py open-items` (exit 0: 55 open points, 53 in specs
01 to 16 and 2 in the phase map; 28 `deferred` rows, 24 in the M1 kickoff and 4 in the finished
M0 kickoff); `CLAUDE.md`; `docs/README.md` (conventions, open points); the decision log
(D-001 to D-113, working agreements); `docs/changes.md` (CH-001 to CH-014); the M1 kickoff
(Deferred findings, Resume here); the phase map (sections 1, 3, 5, 5.1, 5.2, 6, 7, 8, open
points); the I1 plan (owner points, settled by CH-013); spec 16 (sections 1, 3, 4, 11, 13 to 15,
open points); spec 15 section 21; the audits of every `docs/plans/reviews/m1-*.md` (outcome
defer, or ask the owner); the "Not done", "Open points" and "Observations" sections of every
`docs/plans/reports/m1-p1-*.md`; `docs/plans/reports/process-r6-kickoff.md` (which of the 70
earlier deferred rows were closed and why); `docs/specs/reviews/inplace-cleanup-2026-12-06.md`
(S3, S6, S7); `tests/docs/test_roadmap_rules.py` and `tests/docs/roadmap_snapshot.json`.

**Not rows (checked, nothing open).** The M0 kickoff's four `deferred` rows (a finished record;
each names its M1 home: PLG-168, STO-341 to STO-343, DAT-003 and STO-255 parts, register
histories). Report items found closed: FB-5 `SQLITE_READONLY` (now `STO_DB_READONLY`,
`m1-p1-sto-db-readonly.md`); the `STO_DB_BUSY` hint (code matches spec 02's table); Task 21's
worker patch (applied: `worker.py` claims `rebuild_vector_file` only while file writes are
allowed); Task 23's read-only `registry.db` siblings and untested last-step case (STO_DB_READONLY
fix; R10-N2 fixed in FB-14); R1-F4, R1-F5, R1-F6, FB3-F1, RF11-N3, FB13b-F1 to F3, PR-15 to PR-37
of the I1 plan review (closed in their audits). Task 21 open point 3 (stale ids visible to
`check_corpus` until `vector_file_checks`) is described as correct behaviour, not a question.

## Inventory

### Kickoff "Deferred findings"

The close rule: every deferral has a requirement ID, a milestone and an exit test. Where an
existing requirement covers the behaviour, it is named with its spec line; the carry is then a
row in the phase map's section 5.1 (a clause tested in a later phase than its ID; M0 IDs
marked "(M0)") and the ID and exit test in the kickoff row.

| Q | Sources | Item | Class | Outcome (proposed) |
|---|---|---|---|---|
| Q-1 | Kickoff row 1; P1 check 7; reports FB-1, FB-4, FB-9, FB-13b, sto-db-readonly, Task 16, Task 24 ("only CI can confirm"); spec 02 open points 6 and 8 (dbstat branch) | CI green on Windows, macOS and Linux, Python 3.12 and 3.13, including the Windows proof of the STO-163 and STO-193 fixes, R10's give-up path, `readonly_shm`, the drive-relative data home, `_restore` on Windows, FTS5 behaviours and the `dbstat` branch per system | (c) | Placed: RDM-225 (spec 16 line 105) with I1 Task 16 (D-111), milestone M1 phase I1. Exit test: the full matrix of RDM-225 (1) green on the public repository, and the CI log records the `dbstat` branch per system. On green, spec 02 open point 6 and the `dbstat` sentence of point 8 are settled at I1's close |
| Q-2 | Kickoff row 2; `m1-p1-plan-review.md` PR-25 | RDM-102 names "the M0 parts of PLG-912", but PLG-912 (spec 11 line 455) is a placement rule that applies at every milestone, not a requirement delivered in parts, and its map row is not marked `parts` | (d) | Fold into the spec 16 change of Q-24 to Q-29. RDM-102 is an M0 exit row hashed by the RDM-201 snapshot, so the rewording needs the snapshot refreshed: owner question D-2 |
| Q-3 | Kickoff row 3; `m1-p1-r3-records-corpus-layer.md` R3-F5 | A change of the effective `index.lexical` through `tiers.tier`'s derived default (CFG-014) does not discard a running keyword rebuild, which then swaps in an empty `chunk_fts` | (c) | Covered by STO-283 (spec 02 line 451, "Discarding a rebuild": "the transaction that writes a new `index.lexical` value") and STO-053's M1 part. P3 planning clarifies, inside STO-283, that "a new `index.lexical` value" is the effective value, so a `corpus_settings` write of the switch row or of `tiers.tier` that changes it discards (a `spec-writer` clarification, D-022 unchanged). Phase map 5.1 row: STO-283 (P1), the derived-change discard, tested in P3. Exit test: on a T0 corpus with a `rebuild_keyword_index` running with `options.lexical = false`, a write of `tiers.tier = "t1"` deletes the `keyword_rebuild` row and the rebuild restarts with `lexical` true |
| Q-4 | Kickoff row 4; R3 review FB2-F3 | With no per-key order, a held restrictive key resolves to its held value, which can be stricter than both the kept value and another layer's value | (c) | Covered by CFG-116 and CFG-118 (spec 12 lines 566, 568: "the stricter of the kept value and any valid value another layer gives"), D-062, D-070, D-105. P3 gives each restrictive key of spec 12's table an order (its registry entry), a clarification inside CFG-116. Phase map: CFG-118 is already a P3 ID. Exit test: for the held enum key `privacy.cloud_policy` with kept `always` and a corpus value `ask`, resolution gives `ask`; for every restrictive key the result is always one of the two layer values or the held value, never a value neither gives |
| Q-5 | Kickoff row 5; R3 review FB7-R3-2 | `layer_values` blocks removing a row | (b) | Already closed: the FB-13b re-review (same file, "Closed as a side effect: `unset` compares two loads and never validates the layer below as a corpus write"). Remove the kickoff row (CH row: closed by FB-13b) |
| Q-6 | Kickoff row 6; `m1-p1-r6-embeddings.md` FB3-F2 | The embed job must raise the `embeddings` epoch when the returned ids or `rejected` are non-empty, or the guard rolls back an orphaning and its STO-167 records | (c) | Covered by STO-104 (spec 02 line 225: each embedded batch's transaction raises the epoch) and STO-151 (line 315). Phase map 5.1 row: STO-104 (P1), a batch with only rejected vectors, tested in P4 with the embed job. Exit test: a batch whose every vector is rejected and one of whose ids had a live row commits, raises `embeddings`, and keeps the orphaning and the STO-167 failure records |
| Q-7 | Kickoff row 7; `m1-p1-r4-keyword-index.md` FB7-R4-2 | A damaged keyword index raises a raw `sqlite3.OperationalError` (`invalid fts5 file format`) with no code and no hint | (c) | Covered by MST-100 (master spec line 452: every error returned to a caller has a code, message, `retryable` and hint) and MST-102. Placed in P4's keyword leg. If no existing code fits, P4's plan adds one to spec 02's code table as a clarification (`spec-writer`, `spec-reviewer`, CH row); only a reclassing of STO-288's two corruption codes would go to the owner. Exit test: a search on a corpus whose `chunk_fts` shadow table is overwritten returns a coded error or the lexical leg degrades with a notice, and its hint names `doctor` or `rebuild_keyword_index`; the raw SQLite text is not returned |
| Q-8 | Kickoff row 8; report `m1-p1-task-23.md` open point 3 | P4's result cache must drop on `on_relocated` as well as `on_change`: the watch forgets a relocated corpus, so the first check at the new path calls no `on_change` | (c) | Covered by STO-153 (spec 02 line 336: drop result-cache entries when the state changes) with STO-155 (line 337). Phase map 5.1 already has "STO-153 (P1): dropping result-cache entries ... at an epoch change, tested in P4"; extend that row's clause with "and at a relocation (STO-155)". Exit test: a cached query on corpus X, then a relocation of X to a new path with changed content: the next identical query is not served from the cache |
| Q-9 | Kickoff row 9; `m1-p1-r9-indexing-propagation.md` R9-F9 | The expiry pass must visit unchanged sources too, or a crash between an expiry commit and its release leaves a `stored` original never released | (c) | Covered by DAT-077 (spec 01 line 217: "the next expiry pass releases every `expired` version still `stored`"). Phase map 5.1 row: DAT-077 (P1), the pass over sources with nothing due, tested in P2. Exit test: kill the process between an expiry commit and its release; the next ingestion run, which does not change that source, releases its original (`original_state = purged`, `original_purged` event) |
| Q-10 | Kickoff row 10 | Ingestion computes `line_count` with `line_count_of` | (c) | Placed: DAT-104 (spec 01 line 234), already a P2 ID in the phase map (P2 content, "with DAT-104"). Exit test: a P2 parser-fixture test for the four cases of DAT-104 (`"a"`, `"a\nb"`, `"a\nb\n"`, `"\n"`) through the ingestion path, asserting the stored `line_count` equals `line_count_of` |
| Q-11 | Kickoff row 11; spec 04 open point 13; spec 02 open point 19 (pointer); report `m1-p1-fb-13a.md` section 4 | A re-embed list lost in a crash between the commit and the `embed` enqueue; a header change while `index.dense` is off | (c) | Placed: spec 04 open point 13 is the ID, owner "M1 P2 planning". Exit test: P2's plan settles it with a requirement (TIR-063 extended, or ING-002 carrying the ids) and a test that kills the process between the commit and the enqueue and shows the changed chunk re-embedded at the next run; also a test that turns `index.dense` off, changes a header, turns it on, and finds the chunk listed. On settling, open points 13 (spec 04) and 19 (spec 02) are removed and the P1 code comments repointed |
| Q-12 | Kickoff row 12; `m1-p1-r10-rebuild-notice-usage.md` RF14-N1 | A retried relocation's `previous_path` repair works only under the lease generation that failed | (c) | Covered by OPS-161 and OPS-162 (spec 13 lines 287, 288), both P5 IDs, with STO-155. Phase map 5.1 row: STO-155 (P1), the repair under a new lease, tested in P5. Exit test: fail the `relocated` write on A, release and re-take the lease, retry the move: A's epoch carries `relocated` and A's fence is at or above the new generation |
| Q-13 | Kickoff row 13; report `m1-p1-task-06.md` | P6's tools must pass their snapshot to the write-time cross-key check | (c) | Covered by CFG-103 (spec 12 line 535), checked at write. Phase map 5.1 row: CFG-103 (M0), the tool writers, tested in P6. Exit test: through `config set` and `corpus_configure`, a write that breaks a cross-key rule (for example `ingest.chunk.overlap_tokens` above `target_tokens`) is refused with `CFG_VALUE_INVALID` and writes no row |
| Q-14 | Kickoff row 14 | `check_corpus_write` makes no class or scope checks of CFG-251 step 4 | (c) | Covered by CFG-251 (spec 12 line 633), a P3 ID (phase map row `CFG 105-304`), whose `config` tool arrives in P6. Phase map 5.1 row: CFG-251 (P3), step 4's `class` and `scope` reasons at the tool writers, tested in P6. Exit test: a corpus-scope write of a key whose class the writer may not write gives `CFG_KEY_NOT_WRITABLE` with `detail.reason = class`, and one in the wrong scope gives `scope`, in the order class, scope, layer |
| Q-15 | Kickoff row 15; `m1-p1-r5-lease-approvals.md` FB6-N1 | One try at freeing `worker.lock` on a found loss; a server-side holder keeps it until it touches the corpus again | (c) | Covered by STO-195 (spec 02 line 390) and spec 02 section 12, Heartbeat ("may also give the lost lease up itself ... so an idle holder does not keep `worker.lock`"). Phase map 5.1 row: STO-195 (M0), the server-side holder, tested in P6. Exit test: in a server process idle on corpus A while an acquire of corpus B holds the lease mutex, a successor takes A; `worker.lock` is free within one `election_poll_s` after B's acquire returns, without any further touch of A |
| Q-16 | Kickoff row 16; R10 review R10-F1; report `m1-p1-fb-14.md` | The server must follow a relocation as the worker now does | (c) | Covered by STO-155 and STO-191 (spec 02 lines 337, 387). Phase map 5.1 row: STO-155 (P1), the server's lease-holding stores, tested in P6. Exit test: the two orders of R10-F1 run against the server's holder: a job enqueued at the new path runs, and an acquire after a relocation raises the fence once, at the new path, with no "fenced write refused" |
| Q-17 | Kickoff row 17; R9 review, "Note for P6" and FB-12 re-review audit | The history-off job clears only versions superseded at or before its `created_at`; every off switch must enqueue a new job; a commit must read `ctx.now` and `history_searchable` together | (c) | Covered by DAT-074 (spec 01 line 214). The kickoff says "P6 planning", but phase map 5.1 already tests DAT-074's enqueue clause in **P3** ("with the `config` and `corpus_configure` writes"), where the settings writer is built. Proposed: move the row's target to P3 and extend that 5.1 row's clause. Exit test: off, on (a version superseded meanwhile), off again: two jobs exist and the second clears the version superseded between them; a commit test shows `superseded_at` and `history_searchable` come from one read |
| Q-18 | Kickoff row 18; R10 review R10-N5; `m1-p1-spec-clarification-review-fixes.md` | STO-282 could say that orphan collection leaves `tmp/purge-*` files to `recover_moved` | (c) | Wording-only edit of STO-282 now (no approval needed; CH row): after "It first runs `recover_moved` (STO-143)," add "which completes or undoes each move left in `tmp/purge-*`; the temporary-file rule below never deletes a `tmp/purge-*` file (STO-280)". No test change: STO-280's existing test covers the skip. Remove the kickoff row |
| Q-19 | Kickoff row 19; spec 04 open point 14 | The follow-on steps of a delegated `prefix` job (scheduling, cancel or failure with accepted items, acceptance after the job is final) | (c) | Placed: spec 04 open point 14 is the ID, owner M4 planning with spec 09; TIR-125 is M4. Exit test: M4's plan settles (a) to (c) with requirements and a test that cancels a `prefix` job with an accepted item lacking a `follow:` checkpoint |
| Q-20 | Kickoff row 20; spec 04 open point 12; R9 review R9-F5 | Dependents of a replaced or rewritten artifact are not re-checked | (c) | Placed: spec 04 open point 12 is the ID, milestone M5 planning, M6 at the latest. Exit test: the plan of the first milestone that writes an artifact linking another settles it with spec 01 section 9 and a test where replacing an `entity` artifact makes its dependent `relation` stale or re-checked |
| Q-21 | Kickoff row 21; `m1-p1-r12-busy-cap.md` R12-F3 "Left over" | A `cancel` that wins at a preemption, stop, yield or release requeue writes an empty run report | (c) | Covered by MST-093 (master spec line 445: every job writes a run report with timings), placed in M0. Proposed: move the target from "end of M1 (P7)" to **P5**, which builds `job_cancel` and the jobs operations, so the fix ships before P6 exposes cancel; phase map 5.1 row: MST-093 (M0), cancel at a requeue, tested in P5. Exit test: for each of the four requeue paths, a job cancelled while running ends `cancelled` with a run report whose `timings.run_s` is the last run's time (fails on today's code with `timings == {}`) |
| Q-22 | Kickoff row 22; `m1-p1-r7-guard-querylog.md` R7-N3; report `m1-p1-fb-10.md` "Not done"; `process-r6-kickoff.md` ("no home") | Any `set_authorizer` call switches the epoch guard off for texts already seen; each new statement text re-installs the authorizer and expires every prepared statement, a cost never measured. The audit named a "P8", which M1 does not have | (c) | New requirement **STO-348** (spec 02 section 12 or 15, beside STO-345; free in the M1 range `STO 341-349`; within STO-345 and MST-123, no decision changes): "**Authorizer guard kept.** No code calls `set_authorizer` on a write store's connection except the epoch guard's write watch; a source scan of `src/` fails on any other call (a planted-file test shows it catches one). Re-installing the authorizer for a new statement text costs at most 10 % `[CAL]` of the time of a bulk keyword write whose statements vary in text, measured with STO-340." Placed in **P2** (the first bulk writer) for the scan; its `[CAL]` figure is measured by STO-340's benchmarks in P7 (phase map 5.1 row: STO-348 (P2), the cost figure, P7). Exit test: the scan test (red on a planted `set_authorizer(None)` in a scratch file); the P7 benchmark reports the figure beside it. The phase map's count becomes 1,018 (P2: 181); spec 16's map row `STO 341-349` gains "authorizer guard". Remove the kickoff row's "None yet" |
| Q-23 | Kickoff row 23; `inplace-cleanup-2026-12-06.md` S7; CH-010 | Spec 16 open points 6, 7, 11, 12, 13 and 15 are settled placements, and RDM-141 cites point 15 | (b) | Carried as Q-24 to Q-29 and the details section below. Remove the kickoff row once done |
| Q-24 | Spec 16 open point 6 | `worker` command and the list of requirements delivered in parts | (b) | The worker sentence is already in the body: STO-191 (spec 02 line 387, the command wraps the loop) and the map row `MST 034-039` (M1, "worker command"); delete it. The parts list moves to a new section **11.2 "Requirements delivered in parts"** after 11.1 (see details) |
| Q-25 | Spec 16 open point 7 | Estimates in M3: ESC-100's time part in M3, cost fields and ESC-101 to ESC-104 in M4 | (b) | Already in the body: map row `ESC 100` ("parts: time in M3, money in M4") and spec 06's M3 and M4 milestone rows, which agree. Delete the point; ESC-100 stays in the 11.2 list |
| Q-26 | Spec 16 open point 11 | Consent for `cpu-heavy` jobs in M1 (TIR-007) | (b) | Spec 04's M1 milestone row now states "TIR-007 for `free` and `cpu-heavy` jobs (the embed job can be `cpu-heavy`, TIR-061)" and its M4 row the `paid` and `delegated` part, so the placement no longer differs from the owner spec (RDM-003 needs no open point). Body: map row `TIR 007` drops "; open point 11"; section 4 "Delivers" drops "; open point 11". TIR-006's M4 placement is already map row `TIR 006`. Delete the point |
| Q-27 | Spec 16 open point 12 | Raw signal sources (QRY-077) | (b) | Spec 05's M1 row ("QRY-077 for the keyword and dense fields") and M2 row ("QRY-077 for the rerank fields") agree. Body: map row `QRY 077` drops "; open point 12"; section 4 "Delivers" drops "; open point 12". Delete the point |
| Q-28 | Spec 16 open point 13 | Notice rules in M0 (MST-083, MST-201) | (b) | The master spec has no milestone section (its section on prefixes defers to spec 16), so there is no owner-spec placement to differ from. Body: map rows `MST 083` and `MST 201` read "(with API-010 to API-036, spec 10 section 19)" in place of "(open point 13)"; section 3 "Delivers" drops "; open point 13". Delete the point |
| Q-29 | Spec 16 open point 15; S7 | Ledger tolerance: OPS-064 states `budgets.ledger.tolerance_usd` (0.01 `[CAL]`, spec 13 lines 135 and 453) and spec 12 compiles it (line 496), but RDM-141 still reads "to be stated by OPS-064; open point 15" | (b), with D-2 | RDM-141 becomes "... within 0.01 USD `[CAL]` (key `budgets.ledger.tolerance_usd`, OPS-064), and `doctor` flags a larger difference (OPS-064)." RDM-141 is an M4 exit row hashed by the RDM-201 snapshot: the refresh is owner question D-2. Delete the point |
| Q-30 | Kickoff row 24; spec 15 section 21 "Needed from others and not yet stated there"; CH-008; S3 | Specs 03 and 14 do not state that they create files through `private_dir` and `private_file` (SEC-220); spec 09 does not state that prompt templates carry the standing instruction (SEC-017) or that `check_model_files` runs before each load | (b) | Answered by approved requirements, so no decision and no owner change is needed ("owner spec" in the kickoff row means the spec that owns the module): SEC-220 (spec 15 line 347) already says "Every module creates them through `private_dir(path)` and `private_file`"; SEC-017 (line 86) names every prompt kind; SEC-110, SEC-116 and SEC-122 (lines 186, 192, 200) put the file checks at each load; D-038's security posture ("model files loaded only in safe formats", the untrusted-data envelope) covers both. Carry as cross-references (details below), then a `spec-reviewer` pass over specs 03, 09, 14, 15; status stays `approved` (clarification inside approved requirements); tell the owner |

### Phase map

| Q | Sources | Item | Class | Outcome (proposed) |
|---|---|---|---|---|
| Q-31 | Phase map open point 1; `process-r6-kickoff.md` section 4 | Phase sizes: P3 may split into two phases; the point says P3 holds 232 IDs | (c) | Keep the point, owned by P3 planning (a split changes the map's rows only). Correct the count: section 4's rows give P3 **236** IDs (checked: P1 91, I1 6, P2 180, P3 236, P4 167, P5 167, P6 157, P7 13; total 1,017). Wording edit, CH row |
| Q-32 | Phase map open point 2; phase map P3 "New dependencies"; MOD-252 (spec 09 line 508) | MOD-252 puts the Anthropic and OpenAI SDKs in the base install, but no M1 code calls them (providers are M4). MOD-252 already says `keyring` is "added at M4" and `cryptography` "added at M3", yet its map row (`MOD 252`, M1) is not marked `parts` | (d) | Owner question D-1. Whatever the answer, the map row `MOD 252` is marked `parts` (the later-added packages) and MOD-252 joins the 11.2 list, as section 1's rule asks (wording carry in the same spec 16 change) |
| Q-33 | Phase map sections 7 and 8; P1 and P2 "Entry"; section 6 row "`lxml`"; D-107, D-108, D-109 | The stop-1 owner questions (numpy, lxml, `input_fingerprint`, two clarifications, seven phases) are answered, but section 8 still lists them as questions with "Proposal", section 7 lists numpy and lxml as still to ask, and the P1 and P2 entries wait on "the owner's answer ... (section 8)" | (b) | Replace section 8 with one line ("Answered at stop 1: D-107, D-108, D-109; the two clarifications and the seven phases approved with this map"); in section 7 drop the numpy and lxml rows (decided: D-107, D-108); P1 entry: "D-107" for the numpy clause; P2 entry: "`lxml` accepted (D-108)"; section 6 row: "P2 (D-108)". Phase map is living, so in place, CH row |

### Reports and reviews: items with no kickoff row

| Q | Sources | Item | Class | Outcome (proposed) |
|---|---|---|---|---|
| Q-34 | Report `m1-p1-fb-1.md` "Not done" (R1-F1's extra) | `probe_through_wal` builds its URI with `path.resolve().as_uri()` without the extended-length form. A UNC path is refused by STO-013 anyway, but a long external corpus path on Windows is not covered | (c) | Covered by STO-014 (spec 02 line 54: an absolute path is passed with `\\?\` on Windows), placed in M0. Phase map 5.1 row: STO-014 (M0), the read-path probe, tested in P3 (external corpus registration, spec 07). Exit test: on Windows, a corpus registered at a path longer than 260 characters is opened for reading through the probe; skipped nowhere (platform branch inside the test) |
| Q-35 | R9 review RF12-N3 audit ("the plan's Interfaces are corrected at phase close") | The P1 plan's Interfaces still show `regenerate_artifact(...) -> str` without `until` | (c) | The P1 plan is frozen: its task text is not reworded (`.claude/rules/plans.md`). The change is recorded as a deviation in `m1-p1-fb-13a.md`, and `Regeneration` is exported from `ingest`. Settle as: no edit; P4's plan reads the signature from the code and the FB-13a report. CH row not needed (no file changes) |
| Q-36 | `process-r6-kickoff.md` ("the owner's CI-strategy question") | How CI runs once minutes ran out | (a) | Answered and carried: D-111, D-112, I1 plan, RDM-225 |
| Q-37 | I1 plan owner points | Account name, repository names, archive folder, NOTICE patent paragraph, pinned `git-filter-repo` | (a) | Answered and carried (CH-013) |

### Spec open points (long-standing)

Placed means the point has an ID (its open-point number) and a milestone or phase that
settles it. No research was done for these.

| Q | Sources | Item | Class | Outcome (proposed) |
|---|---|---|---|---|
| Q-38 | Spec 01 open point 1 | OS download metadata attribute names unchecked | (c) | Not placed. Place in P2 (origin records at acquisition): P2 planning has a `researcher` (web only) confirm the three mechanisms before the task; then the point is settled in the body |
| Q-39 | Spec 02 open point 6 | Mapped-reader ordering and unlink behaviour per system | (c) | Placed: I1 Task 16 CI (Q-1); settled at I1's close on green |
| Q-40 | Spec 02 open point 8 | `dbstat` per build; size and time figures | (c) | Placed: `dbstat` branch by CI (Q-1); figures by STO-340 in P7 |
| Q-41 | Spec 02 open point 10 | Platform claims (exFAT, FUSE, real sync folders, scanners) | (c) | Placed: P7, asked of the owner first (phase map sections 6 and 7) |
| Q-42 | Spec 02 open point 13 | `data.check.sample_pct` has no user | (c) | Placed: P5 (phase map P5 carry-forward) |
| Q-43 | Spec 02 open point 15 | Leftover `*.tmp` that `collect_tmp` does not reach; spec 13 `doctor` row | (c) | Placed: P5 ("To settle in M1"; phase map P5 carry-forward) |
| Q-44 | Spec 02 open point 19 | Pointer to spec 04 open point 13 | (c) | Merged with Q-11 |
| Q-45 | Spec 02 open point 21; report `m1-p1-task-21.md` open point 1 | bm25 drift after replaced keyword rows | (c) | Placed: P4 (keyword leg) |
| Q-46 | Spec 02 open point 22 | Which path calls `trigram_search` | (c) | Placed: P4 (keyword leg) |
| Q-47 | Spec 03 open point 1 | Wheels for Ruby, PHP, Kotlin grammars | (c) | Placed by its text ("when M1 is implemented"): P2, checked with the register entries (SEC-302) |
| Q-48 | Spec 03 open point 2 | Footnotes, text boxes, comments in the Office libraries (ING-333) | (c) | Placed: P2 (parser tasks) |
| Q-49 | Spec 04 open point 9 | Unmeasured T4/T5 values | (c) | Placed: `[CAL]` values measured in M5 and M6 |
| Q-50 | Spec 04 open points 12, 13, 14 | See Q-20, Q-11, Q-19 | (c) | Merged |
| Q-51 | Spec 05 open point 8 | Snowball stop-word list licence before bundling | (c) | Not placed. M1 bundles stop words (spec 05 M1 row, "normalization and stop words"): place in P4 planning, a licence check of the list file (CLAUDE.md rule 5) and a register entry before the task; a licence outside SEC-301's allow-list goes to the owner |
| Q-52 | Spec 05 open point 9 | Unmeasured query-pipeline values | (c) | Placed: `[CAL]`, calibrated from spec 14 labels (M3) |
| Q-53 | Spec 05 open point 11 | Bar for report artifacts | (c) | Placed: M6 plan |
| Q-54 | Spec 06 open point 10 | Unmeasured escalation values | (c) | Placed: M3 |
| Q-55 | Spec 07 open point 9 | Host behaviour from documentation only; linking thresholds | (c) | Partly placed. Host parts: P6 (host differences, start-up tests); linking thresholds: M5. Proposed: name P6 and M5 in the point |
| Q-56 | Spec 08 open points 1 and spec 09 open point 1; spec 16 M2 risk row | `nli` CPU latency and input limit | (c) | Placed: M2 (MOD-063 timing run, bake-off) |
| Q-57 | Spec 08 open points 2, 3, 4 | Conflict audit job; cross-corpus rulings across a team; paraphrased copies | (a) | Known limitations recorded as "not planned" in spec 16 section 12 (OPS-280 and the list there); each needs a decision before it is placed |
| Q-58 | Spec 08 open point 6 | Trust-ranking patent family | (a) | Kept on purpose as a standing limitation (in-place clean-up audit, S6): the condition is met by CFL-116 |
| Q-59 | Spec 09 open point 2 | Host-delegated throughput | (c) | Placed: M4 plan (spec 16 M4 risk row) |
| Q-60 | Spec 09 open point 3 | Estimated speeds of GPU, Apple and some models | (c) | Placed: timing run (MOD-060) as each model arrives; the Qwen3 reranker adapter in the M2 plan |
| Q-61 | Spec 10 open point 11 | Search cursor lifetime during a backfill | (c) | Placed by its text ("Measure at M1"): P6 (paging over the API) |
| Q-62 | Spec 10 open point 14 | MCP revision and `clientInfo.name` of Claude Code | (c) | Placed: P6 (host differences); the check needs the plugin installed in a host, asked of the owner first (phase map section 7) |
| Q-63 | Spec 10 open point 17; spec 11 open point 5; RDM-114 | Unmeasured API limits; first-start build time and timeout | (c) | Placed: RDM-114 in P7 |
| Q-64 | Spec 11 open points 1, 18 | Empty options; Windows launcher form and failed start | (c) | Placed: P6 start-up tests on each platform |
| Q-65 | Spec 11 open point 10 | Other hosts' configuration formats | (c) | Placed: P6 (documentation) |
| Q-66 | Spec 11 open point 17 | Hook limits and other plugin values | (c) | Placed: P6, measured where P7's first-use runs allow |
| Q-67 | Spec 12 open point 9 | Per-key ranges filled by each plan | (c) | This is a standing practice, not a question. Proposed: carry it as one sentence after CFG-102 ("Each milestone's plan fills a key's bounds from its owner's requirement text; a value an owner needs outside the default range is a defect reported to that owner") and remove the point (wording-only, CH row) |
| Q-68 | Spec 13 open point 10 | Export, snapshot, near-duplicate rates; `status` targets; hard links on Windows | (c) | Placed: P7 under STO-340 ("STO-340 applies"); proposed: name spec 13's figures in the phase map's P7 content, where only spec 02 and four other IDs are listed. Hard links: P5 snapshot tests on three systems |
| Q-69 | Spec 14 open point 2 | MuSiQue's Wikipedia passages share-alike | (c) | Placed: with the first dataset fetch, EVL-121 (M2) |
| Q-70 | Spec 14 open point 3 | Spread of per-query differences | (c) | Placed: first real runs (M1 golden runs report it; tables revised in M3) |
| Q-71 | Spec 14 open point 4; spec 16 M3 risk row | Sparse feedback | (c) | Placed: the first release reports the observed rate (P5, feedback and metrics) |
| Q-72 | Spec 14 open point 7 | An unanswerable query becomes answerable unseen | (c) | Known limitation of the 5.4 check; placed with the unanswerable templates, M3 |
| Q-73 | Spec 14 open point 8 | `fx-` fixtures not written | (c) | Standing rule: authored in the milestone that first uses each (P2 for the ingestion and secret-scan sets) |
| Q-74 | Spec 15 open point 7 | Windows locale-independent erase/permission method (SEC-221) | (c) | Placed: P5 plan (SEC-221 is a P5 ID) |
| Q-75 | Spec 15 open point 9 | Entropy and scan-rate values | (c) | Placed: P2 (secret scan), calibrated with the spec 14 fixtures |
| Q-76 | Spec 15 open point 12 | Endpoint lists | (c) | Placed: P3 for the model-download hosts (egress), M3 for the catalog host, M2 for dataset hosts (EVL-121) |
| Q-77 | Spec 15 open point 15 | spaCy packages and the pickle test | (c) | Placed: M5 plan |

## Carry details for Q-23 to Q-30

### Spec 16 (Q-2, Q-24 to Q-29, Q-32)

One spec 16 change, `Last changed` set to its CH row. Wording and structure only, no
placement changes (RDM-201: no "A user can" sentence changes), so status stays `approved`;
a `spec-reviewer` pass is still worth it because a test and the snapshot move with it.

1. **RDM-003** (section 1, not hashed): "This file adds no behaviour. Every placement that
   differs from an owner spec's milestone section, or that resolves a conflict between two, is
   listed under "Open points" with the reading followed; every requirement delivered in parts
   is listed in section 11.2."
2. **New section 11.2 "Requirements delivered in parts"**, after 11.1 and before section 12:
   one sentence ("Each requirement below is delivered in parts and placed at its first part;
   its map row says `parts`. A later part is exercised by its milestone's exit criteria, not by
   a second placement.") and the ID list of open point 6 unchanged (DAT-003 ... CFG-906), plus
   MOD-252 (Q-32). The "Need, from, met by" row "Every requirement in exactly one milestone"
   may add "section 11.2".
3. **Map rows**: `TIR 007` and `QRY 077` drop "; open point 11" and "; open point 12";
   `MST 083` and `MST 201` read "(with API-010 to API-036, spec 10 section 19)"; `MOD 252`
   gains its `parts` note (Q-32); `STO 341-349` gains "authorizer guard" if STO-348 is added
   (Q-22).
4. **Delivers paragraphs** (not hashed): section 3 drops "; open point 13"; section 4 drops
   "; open point 11" and "; open point 12".
5. **RDM-141** (M4 exit, hashed): "(key `budgets.ledger.tolerance_usd`, OPS-064)".
6. **RDM-102** (M0 exit, hashed), PR-25: "... the command-line parity test (PLG-902), and the
   M0 parts of PLG-905 and PLG-906 (placed as PLG-912 says) pass against test-only tools on
   Windows, macOS and Linux." (only if D-2 option A).
7. **Open points** section: points 6, 7, 11, 12, 13 and 15 removed; the section reads "None.
   (Numbers 1 to 15 were used; they are not reused.)" (`doc_check.py open-items` skips
   "None.").
8. **`tests/docs/test_roadmap_rules.py`**: `test_parts_rows_listed_in_open_points__RDM_003`
   becomes `test_parts_rows_listed_in_section_11_2__RDM_003`; it reads the IDs from
   `_section(text, "### 11.2", "## 12.")` instead of the open-points slice and the regex
   `^6\. (.*?)(?=^7\. )`; the rest (single IDs, "X to Y" spans, `` `ABC nnn-nnn` `` rows,
   `>= 30` parts rows, no unlisted row) is unchanged. Red first: with 11.2 present but one ID
   (for example ESC-100) left out, the test fails. It is RDM-003's only test, so it must stay.
   The module docstring keeps "RDM-003".
9. **`tests/docs/roadmap_snapshot.json`** (after D-2): `uv run python
   tests/docs/test_roadmap_rules.py --update-snapshot`; only `M4.exit_criteria.RDM-141` (and
   `M0.exit_criteria.RDM-102` under D-2 option A) change; every `user_can` hash is unchanged.
   The commit message says so (the test's docstring).
10. **Citations elsewhere**: none live. The M0 plan's line naming "spec 16 open point 6"
    (the M0 test list) is frozen plan text; the CH row resolves it.
11. Checks: RDM-006's script, `uv run python tools/spec_check.py`, `uv run python
    tools/doc_check.py decisions`, `uv run pytest -q tests/docs tests/tools`.

### Spec 15 section 21 (Q-30)

| Spec | Where | Proposed sentence |
|---|---|---|
| 03 | ING-060 (line 101), end | "The temporary copy and the stored original are created through `private_dir` and `private_file` (SEC-220)." |
| 14 | EVL-155 (line 430), after the first sentence | "The `evals/` directory and both files are created through `private_dir` and `private_file` (SEC-220)." |
| 09 | MOD-198 (line 452), after the first sentence | "A template that places document text carries the standing instruction of SEC-017 in its system part, so the instruction is part of `prompt_sha256`." |
| 09 | MOD-183 (line 420), before "Spec 15 owns ..." | "Before each load, not only at download, the loader runs `check_model_files` (spec 15): the format test of SEC-110 over the files on disk (for a `spacy-package`, over the installed package, SEC-116) and the size or hash check of SEC-122; a model that fails is not loaded." |
| 15 | Section 21 | The table "Needed from others and not yet stated there" is removed (or reads "None."); its two rows join "Needed from others and already met": "Spec 03: the temporary copy through `private_dir` and `private_file` (ING-060, SEC-220). Spec 14: `evals/` likewise (EVL-155). Spec 09: the standing instruction in prompt templates (MOD-198, SEC-017); `check_model_files` before each load (MOD-183)." |

Specs 03, 09, 14 and 15 then name D-038 in their headers if `doc_check.py decisions` asks
(spec 09 already does). Tests come with the phases that build each: ING-060's mode in P2
(POSIX `0600` on the temporary copy), MOD-183's load check in P3 (a file swapped for a pickle
after download is refused at load), EVL-155's modes in P5; MOD-198's sentence with the first task that
builds a prompt template placing document text (its plan names the test).

## Owner questions (class d)

### D-1. MOD-252's SDK clause (Q-32; affects P3, M1)

MOD-252 puts the Anthropic and OpenAI SDKs in the base install from M1, but nothing in M1
calls a provider (paid work is M4; spec 16 section 14). The phase map left it to the P3 plan
to add them or to propose moving the clause; answering now lets P3 plan its dependencies.

| Option | What changes | Cost |
|---|---|---|
| A. Add the SDKs at M4 (Recommended) | MOD-252 reads "the Anthropic and OpenAI SDKs (added at M4)", as it already says for `keyring` (M4) and `cryptography` (M3); map row `MOD 252` marked `parts`, listed in 11.2 | Spec 09 and spec 16 wording, one `spec-reviewer` pass; MOD-252's M1 test checks the M1 packages only |
| B. Add them in M1, as written | P3 adds both SDKs and their transitive packages to the lock | Two register entries with release histories read (SEC-302) plus their dependencies; a larger install for every M1 user and supply-chain exposure for code that is never called until M4; lock churn when M4 updates them |
| C. Leave it to the P3 plan | Nothing now | The same question returns during P3 planning |

Recommendation: **A**. It follows the pattern MOD-252 already uses for two other packages,
keeps unused network clients out of the first release, and nothing in M1 needs them. Risk:
an M4 dependency check happens later rather than now, which M4's plan does anyway. Fairly
sure (no M1 requirement calls a provider; spec 16 section 14 confirms nothing paid before M4).

### D-2. Refresh the RDM-201 snapshot for two exit-criterion wording edits (Q-2, Q-29; affects this close)

The test that guards spec 16's "A user can" paragraphs and exit criteria says its snapshot is
refreshed "after the owner agreed to a change". Two exit rows need wording fixes that change
no delivery: RDM-141 (M4) still cites a removed open point, and RDM-102 (M0) names "the M0
parts of PLG-912", a rule that is not delivered in parts (PR-25).

| Option | What changes | Cost |
|---|---|---|
| A. Reword both and refresh the snapshot (Recommended) | RDM-141 and RDM-102 as in the carry details; two hashes change; commit message says so | One command; the M0 exit row's wording changes after M0 closed, though not what M0 delivered |
| B. Reword RDM-141 only; for PR-25 mark the map row `PLG 912` as `parts` and leave RDM-102 | One hash changes | PLG-912 is then listed as delivered in parts, which is a stretch of section 1's rule |
| C. Reword neither | Open point 15 stays (its "open point" citation inside RDM-141 must keep a target); PR-25 stays open | Spec 16 keeps a settled point open until M4 planning |

Recommendation: **A**. Both are citation and wording fixes; RDM-201 itself needs the owner
only when a milestone's delivery changes, and neither does. Very sure of the facts; the only
judgement is whether a post-close edit of M0's exit wording is acceptable.

## Counts

| Class | Count | Rows |
|---|---|---|
| (a) | 4 | Q-36, Q-37, Q-57, Q-58 |
| (b) | 10 | Q-5, Q-23, Q-24, Q-25, Q-26, Q-27, Q-28, Q-29, Q-30, Q-33 |
| (c) | 61 | Q-1, Q-3, Q-4, Q-6 to Q-22, Q-31, Q-34, Q-35, Q-38 to Q-56, Q-59 to Q-77 |
| (d) | 2 | Q-2 (D-2), Q-32 (D-1) |

Total 77 rows. Q-29 is (b) with its snapshot step under D-2. New requirement ID proposed:
STO-348 (Q-22). Kickoff rows proposed for removal: Q-5 (closed), Q-18 (after the wording
edit), Q-23 (after the spec 16 change), Q-30 (after the carry); target changes: Q-17 (P6 to
P3), Q-21 (P7 to P5). Phase map 5.1 gains rows for STO-283, STO-104, DAT-077, STO-155 (two
clauses), CFG-103, STO-195, MST-093, STO-014, STO-348 and extends STO-153 and DAT-074.

## Answers (owner, 2026-12-06)

| Question | Answer | Carried as |
|---|---|---|
| D-1 (Q-32) | A: the SDKs are added at M4 | MOD-252 reads "(added at M4)" for the SDKs; map row `MOD 252` marked `parts` and listed in spec 16 section 11.2; phase map open point 2 removed |
| D-2 (Q-2, Q-29) | A: reword RDM-141 and RDM-102, refresh the RDM-201 snapshot | Spec 16 change of the carry details, items 5, 6 and 9 |
| STO-348 (Q-22), asked as a change in substance | Added; spec 02 stays `approved` after a `spec-reviewer` pass | Spec 02 section 15 beside STO-345; phase map count 1,018 |

Every other Outcome above is carried as proposed by the coordinator (classes b and c); the CH row of the carry names this file.
