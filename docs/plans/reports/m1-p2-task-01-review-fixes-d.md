# M1 P2 Task 01 review fixes (d): re-embed marks, and the recheck's must-fix and should-fix findings

Spec edit only, uncommitted. Files: `docs/specs/01-data-model-and-provenance.md`,
`02-storage.md`, `03-ingestion.md`, `04-retrieval-tiers.md`, `13-operations.md`,
`15-security-and-privacy.md`, `16-roadmap.md` and `docs/plans/2026-11-29-m1-phases.md`. Every
spec header reads "Last changed 2026-12-11 (CH-054)". No status changed. Inputs: the owner's
decision of 2026-12-11 (re-embed marks) and `docs/specs/reviews/p2-planning-review-fixes-recheck.md`.

## 1. Re-embed marks (owner, 2026-12-11)

| ID or section | Change |
|---|---|
| Spec 02 section 5, table | New table `reembed_marks`: primary key (`model_fingerprint`, `chunk_seq`), without rowid, `marked_at`; no foreign key to `chunks` (as `embeddings`, STO-073) |
| Spec 02 section 5, new block "Re-embed marks" | Schema (`0002_m1.sql`, amended in place under STO-251, additive); writer (the lease holder through `VectorIndex.mark_reembed`, called by `index_changes`; one row per id and per space whose `state` is `active` or `building`; a duplicate is avoided by `INSERT ... SELECT ... WHERE NOT EXISTS (...)` inside the holder's `BEGIN IMMEDIATE` transaction, with no upsert and no `REPLACE`, so the first `marked_at` stays; with no space nothing is written); reads (`marked`, `count_marked`, primary key only); deletion (`add` or `copy_vector` of that id and space, a refused vector included; `unmark` for an id no longer indexed; the unindexing orphan transaction; deletion of the space); visibility (outside the visible set); export and snapshots (**kept** with the vectors they describe, dropped with them when `include_vectors = false`, since a copied stale vector without its mark would serve old text with nothing to replace it); disk usage (under embeddings) |
| STO-103, STO-107, STO-109 | Unindexing deletes the chunk's marks; deleting a space deletes its marks; `add` deletes the id's mark whether it writes or refuses; STO-109's tests gain the mark clauses (refused and valid `add`, a mark written twice, no space, unindexing, space deletion) |
| STO-151 | `reembed_marks` named outside the visible set |
| Spec 02 section 12, `pause_reason` | `held` removed |
| STO-160 | `append_in`, `release_in`, the hold and their tests removed. `enqueue_in` kept: it has a real user, the end-of-run `embed` job, whose presence check and insert run in one fenced holder transaction (S-2). Both forms take `needs_consent` and `deferred`; storage does not decide consent: the caller passes `needs_consent` for `paid`, `delegated`, or `cpu-heavy` after a `pending` answer (S-7). Consent start mandatory, `consent` wins over `deferred`, `deferred` start kept, with tests |
| STO-164, STO-197 | `held` clause and the fence entry for `append_in` and `release_in` removed |
| Spec 02 section 18 | `VectorIndex` gains `mark_reembed`, `marked`, `count_marked`, `unmark`; `JobQueue` M1 list: `enqueue_in` and the `deferred` start; the runner reads `unit_details` before `finish` (S-10) |
| Spec 02 section 21 | M1 parts of STO-160, STO-162, STO-168, STO-197 updated; `reembed_marks` in the M1 tables; the uses row rewritten |
| TIR-025 | A changed indexed chunk is marked in every `active` or `building` space (`mark_reembed`) and listed in `reembed`; with dense off nothing is marked |
| TIR-026 | A `reembed`-only delta names no `embed`; its mark is taken up by the space's `embed` job |
| TIR-028 `embed` row | Class from an estimate over wanting plus marked chunks |
| Spec 04 2.4, 2.5 | Vector row and `IndexDelta` text use marks |
| Spec 04 5.3 | Step 1 selects wanting and marked chunks of the space (wanting first); step 5 deletes marks with the write and leaves out a chunk whose index-text hash changed during the batch (its mark stays). The "Re-embed job" table is replaced by "Re-embed marks" and "The end-of-run `embed` job" (four steps: count and presence check, estimate with the no-timing case, class and TIR-007, write through `enqueue_in` with a re-check) |
| TIR-061 | Estimate counts wanting plus marked chunks; no-timing case shows MOD-066's `basis`; notice `TIR_EMBED_QUEUED` (S-4) |
| TIR-063 | Trigger, durability, consumption, cancel; tests: commit and rollback, one mark for two changes, no embedder, kill after commit, cancelled `embed` job, class from wanting plus marks, no second job while one is present, dense off |
| TIR-125 | The follow-on unit marks chunks; the owning `prefix` job writes the end-of-run `embed` job |
| TIR-007 table, notice table | Rows for the end-of-run `embed` job (S-3); `TIR_EMBED_QUEUED` |
| Spec 04 open point 16 | Removed; (b) settled: a cancelled or failed `embed` job leaves its marks for the next `embed` job. "Numbers ... 15 and 16 were used" |
| ING-251 | (1) marks in the document transaction; (2) one end-of-run `embed` job per space, presence check including a paused one, class from wanting plus marks, `enqueue_in` |
| Spec 03 section 22 | Row 02 rewritten |
| Spec 13 section 3, OPS-017, OPS-032, OPS-089 | `held` and the set consent removed; OPS-032 back to "An approval covers only the job and estimate shown" |
| OPS-020 table | Rows for the end-of-run `embed` job (S-3) |
| Spec 13 section 8 | `include_vectors = false` drops the marks too; kept vectors keep theirs |
| Spec 16 | Rows `STO 160-168`, `STO 170-281`, `TIR 021-070` updated |
| Phase map | Section 5: STO-160, STO-162, STO-168 rows updated, STO-197's P2 row removed. 5.1: TIR-025 and STO-102/103/107/109 mark clauses tested in P2. 5.2: TIR-063's `building` space (M3) |

### How M1 handles the `cpu-heavy` consent of the end-of-run job

M1 has no consistent path for a `cpu-heavy` job above `budgets.consent.cpu_heavy_ask_minutes`.
Spec 13 section 19 delivers steps 1, 6 and 7 of the consent procedure in M1. Step 7 records a
pending approval and enqueues the job `paused` with `wait_for = cost`. That approval has kind
`consent`, but OPS-088 defines `consent` only for a `paid` or `delegated` job or an overrun,
and spec 13 section 19, spec 16 (`OPS 088-089` parts) and phase map 5.2 place kind `consent` in
M4. Within the line (`approved_told`), and above it on a host that answers by elicitation
(step 6), M1 is consistent. Without elicitation, or on a `deferred` answer, it is not. This is
MF-3, and it applies to every `cpu-heavy` job, including TIR-028's dense-on `embed` job. As
asked, I wrote nothing new. The end-of-run job goes through TIR-007 like any other `cpu-heavy`
`embed` job: "Any other answer is applied as TIR-007 states." I added no consent kind, no set
consent and no M1 placement. The owner decides MF-3.

## 2. Other must-fix findings

| Finding | Change |
|---|---|
| MF-4 | The golden vector passes slot values directly (`options` holds exactly three keys). The expected compact JSON of both arrays is written in the spec. I checked the arrays against the rules: they are correct as the review gives them (keys sorted, `disabled` sorted, `ß` written as itself, `1.15` shortest form). The `options` table gains a "JSON type, in key order" column taken from spec 12's types: number keys with fractional defaults are float (`.base64_min`, `.hex_min`, `.heading_size_ratio`, `.min_confidence`), the others integer. The number rule now covers each type. A whole-valued float case was added. The encoding sentence names the JSON types |
| MF-5 | ING-352 uses the review's text, and its hint names `retry_failed`. Test clause added |
| MF-6 | SEC-093 adds `-c protocol.<name>.allow=never` for `file`, `git`, `ssh`, `http`, `https` and `ext`, and says why. The `GIT_NO_LAZY_FETCH` claim is reworded as the review asks. `protocol.ssh.allow=always` is added to the M1 test and to the M7 exit test. S-13: "the git versions that support it" (no web access) |
| MF-7 | STO-288's clause moved to row `STO 285-300` (`parts`); S-15: header now CH-054 |

Hex values, computed with `python3 -I -c` and `hashlib` (nothing installed), and checked again
against the bytes as written in the spec:

| Value | SHA-256 |
|---|---|
| `secret_rules_fingerprint` | `92f1f935e32df2a30e6525029ac3bf85663706d77d432098c40df01bfb588442` |
| processing fingerprint, `heading_size_ratio` 1.15 | `d48c2124496acd8057962a36ebb741629b0ca1b79c911619307a51469b60cbaa` |
| processing fingerprint, `heading_size_ratio` given as integer 2 (written `2.0`) | `5445c6d036bb5d15f6b2183fc66e66a67d7e9b46acbe4a81f238dfc7fc46768a` |

## 3. Should-fix findings

| Finding | Change |
|---|---|
| S-1 | Spec 01 `processing_fingerprint` column names the ingestion settings and spec 03 section 4 |
| S-2, S-5, S-6 | Covered by section 1: the presence check counts a paused job, the end-of-run write re-checks in one fenced transaction, and no set or held job remains |
| S-3 | TIR-007 and OPS-020 rows: end of an ingestion run `ingestion_handoff` / `eager`; end of a `prefix` job (M4) `system` / `one_off` |
| S-4 | Notice `TIR_EMBED_QUEUED`, in the run report of the job that wrote it, with estimate, `basis` and the `pause` hint; no stored timing: MOD-066's estimate with `basis` |
| S-7 | STO-160 `needs_consent` argument, set by the caller |
| S-8 | "sorted by Unicode code point" |
| S-9 | ING-001's test reads a running or stopped job's detail, or a short finished run's report spans |
| S-10 | The runner reads `unit_details`, then calls `finish(job_id, state, result, report)`. This is safe because only the holder writes a running job's checkpoints, and a lost lease raises in `finish` (STO-162, STO-168, `JobQueue` row). This matches the current `finish(..., report=...)` signature in `src/retrellysrag/storage/jobs.py` |
| S-11 | A span not observed by the process writing the checkpoint is omitted |
| S-12 | Spec 15 open point 16: option 3 dropped; "M7 planning decides; the exit test checks the choice" |
| S-14 | SEC-301: the override holds only while the locked version equals the one named; a new override needs an owner decision |

## 4. Not applied, and points for the coordinator

- **MF-3** (approval kind `consent` for `cpu-heavy` in M1): left to the owner, as section 1 says.
- **No new STO ID.** I first wrote the marks as STO-074. That ID falls in the phase map's P1 row
  `STO 032-302`, so the totals test and the completed P1 plan's map test would fail. The rules
  are therefore a section 5 aspect block, with their test clauses on STO-109 and TIR-063, and
  their P2 testing is listed in phase map 5.1.
- **Beyond the owner's decision (for the reviewer):** (a) step 5's hash re-check, which keeps a
  mark when a chunk changes while its batch embeds. This matters only with
  `data.worker.max_running_jobs` above 1. (b) The end-of-run job of a `prefix` job (M4), with
  origin `system`. (c) The notice code `TIR_EMBED_QUEUED`. (d) SEC-301's "owner decision for a
  new override" (S-14).
- **Stale code comments in `src/`** (I did not edit them). `src/retrellysrag/tiers/indexing.py`
  lines 91 to 93 ("The re-embed list lives in the `embed` job's parameters ... until M1 P2 writes
  the job in the commit's transaction"), `src/retrellysrag/ingest/propagate.py` lines 891 to
  892 and `src/retrellysrag/ingest/commit.py` lines 73 to 75 describe the job-parameter design.
  No `src/` or `tests/` file names `held` (as a pause reason), `append_in`, `release_in`,
  `reembed_chunk_ids` or spec 04 open point 16.
- **A test against TIR-026:** `tests/tiers/test_indexing.py` line 953 asserts `embed` is named
  for a `reembed`-only delta, which TIR-026 has excluded since CH-051.
- **The P2 plan** (`docs/plans/2026-12-10-m1-p2-ingestion.md`, draft) still uses the held design:
  choice 1, the `storage/jobs.py` row, the `JobQueue` sketch (`append_in`, `release_in`), U4,
  and the tests near its lines 935 to 958, 1448, 1496 and 1640.
- No other living file cites spec 04 open point 16. The review reports `-b` and `-c` are records.

## Proposed CH-054 row

| CH | Date | Files | Change | Why |
|---|---|---|---|---|
| CH-054 | 2026-12-11 | `docs/specs/01-data-model-and-provenance.md`, `docs/specs/02-storage.md`, `docs/specs/03-ingestion.md`, `docs/specs/04-retrieval-tiers.md`, `docs/specs/13-operations.md`, `docs/specs/15-security-and-privacy.md`, `docs/specs/16-roadmap.md`, `docs/plans/2026-11-29-m1-phases.md` | The re-embed list becomes durable marks: table `reembed_marks` (`0002_m1.sql`) written by `index_changes` in the changing transaction per `active` or `building` space, deduplicated without upsert, deleted by `add`, `copy_vector`, unindexing and space deletion, kept in export and snapshot copies with the vectors; the space's `embed` job selects wanting and marked chunks; one end-of-run `embed` job per space when none is `queued`, `running` or `paused`, classed from wanting plus marks, through TIR-007, written by `enqueue_in` after a re-check; notice `TIR_EMBED_QUEUED`; origin and mode rows in TIR-007 and OPS-020. Removed: the `held` pause reason, `append_in`, `release_in`, the 5,000-id cap, `reembed_chunk_ids`, coalescing, the set consent (OPS-032, OPS-089) and spec 04's "Re-embed job" table. Spec 04 open point 16 settled (question: what of the stale vectors a cancelled re-embed job leaves serving? answer: a cancelled or failed `embed` job leaves its marks, and the next `embed` job re-embeds them). STO-160 `needs_consent` set by the caller; STO-168 report read before `finish`; ING-352's new sync; ING-295 spans and test source; spec 03 golden vector bytes and hashes, JSON types of `options`, code-point sort; SEC-093 per-protocol `never` and `protocol.ssh.allow=always` in its tests; spec 15 open point 16 option 3 dropped; SEC-301 override scope; spec 01 fingerprint column; spec 16 STO-288 row | owner, 2026-12-11 (re-embed marks); `docs/specs/reviews/p2-planning-review-fixes-recheck.md` MF-1 to MF-7, S-1 to S-15 |

## Checks

| Command | Exit | Result |
|---|---|---|
| `uv run python tools/spec_check.py` | 0 | 1893 defined, no duplicates, 0 undefined; 396 ranges, 0 problems |
| `uv run python tools/doc_check.py decisions` | 0 | no problem |
| `uv run python tools/doc_check.py open-items` | 0 | listing; spec 04 lists open points 9, 12 and 14 only |
| `uv run pytest -q --suite docs --suite config --suite pipeline` | 1 | 947 passed, 1 failed: `test_m0_order_of_work__RDM_210` (P2 plan in draft), as expected |

## Addendum: CH-055, the `cpu-heavy` case of approval kind `consent` in M1 (owner, 2026-12-11, MF-3)

This addendum is added at the end because this file is a record. It closes the M1 gap that
section 1 reported. Files touched: `docs/specs/13-operations.md`, `docs/specs/16-roadmap.md` and
`docs/specs/04-retrieval-tiers.md`, each now "Last changed 2026-12-11 (CH-055)", and
`docs/plans/2026-11-29-m1-phases.md`. I did not edit the P2 plan.

| ID or section | Change |
|---|---|
| Spec 13 section 4, step 7 | A job's pending approval has kind `consent` (OPS-088). A `cpu-heavy` job waits with `wait_for = cost` and reserves nothing |
| OPS-088 | Kind `consent` is "a `paid`, `delegated` or `cpu-heavy` job waiting `paused`". For `cpu-heavy`: `wait_for = cost`, the screen shows time and not money (D-092), and no money is reserved |
| OPS-089 | The re-check of cloud permission and budget, and the reservation, apply to a `paid` or `delegated` job. Approving a `cpu-heavy` job shows a fresh time estimate, re-checks nothing, reserves nothing, then writes the event, sets `consent_ref` and queues the job. The `consent` (`cost`) row says a `cpu-heavy` job has no re-check. Deny and expire are unchanged. The `overrun` row stays `paid` and `delegated` only (OPS-033) |
| Spec 13 section 19 (milestones; the file has no section 21) | M1: pending approvals of kinds `tool_call` and `download`, and of kind `consent` for a `cpu-heavy` job. M4: kind `consent` for `paid` and `delegated` jobs with `overrun`, and kind `cloud_permission` |
| Spec 16 row `OPS 088-089`, section 11.2 | The parts now say the `cpu-heavy` case of `consent` is M1; the rest is M4 |
| Phase map 5.2 | Row OPS-088, OPS-089 split as above: the `cpu-heavy` case is M1, built in P3 with pending approvals and `retrellys approve`. No section 5 row is needed, because OPS-088 and OPS-089 are M1 IDs that the assignment already gives to P3 |
| TIR-007 | On `pending` the job is enqueued with `needs_consent` and waits on a pending approval of kind `consent` (from M1 for `cpu-heavy`) |
| TIR-063 (tests) | A new clause covers an end-of-run job estimated over 30 minutes on a host without elicitation. The job is `paused` with `consent`, `wait_for = cost` and the `approval_id` of a pending `consent` approval. `retrellys approve` queues it, and a denial cancels it and keeps its marks |

**RDM-201, "A user can" (M1).** The sentence already says "approve gated actions at a
terminal". Approving a long embed or a first ingest with `retrellys approve` is that same act
and the same command, so I left the sentence unchanged. Two further reasons: changing it
changes what M1 promises users, and `tests/docs/test_roadmap_rules.py::test_user_can_and_exit_criteria_match_snapshot__RDM_201`
compares the sentence with a snapshot outside my files. If the owner wants it named, the
wording could be "approve gated actions and long `cpu-heavy` jobs at a terminal", with the
snapshot updated in the same change.

### Proposed CH-055 row

| CH | Date | Files | Change | Why |
|---|---|---|---|---|
| CH-055 | 2026-12-11 | `docs/specs/13-operations.md` (section 4 step 7, OPS-088, OPS-089 and its table, section 19), `docs/specs/16-roadmap.md` (row `OPS 088-089`, 11.2), `docs/specs/04-retrieval-tiers.md` (TIR-007, TIR-063), `docs/plans/2026-11-29-m1-phases.md` (5.2) | Approval kind `consent` covers a `cpu-heavy` job (`wait_for = cost`, time not money, no reservation, no cloud or budget re-check). That case is placed in M1 and built in P3 with pending approvals and `retrellys approve`. `consent` for `paid` and `delegated` jobs, its `overrun` wait and kind `cloud_permission` stay M4. TIR-007 names the approval kind, and TIR-063 tests a long end-of-run `embed` job approved or denied through it. The M1 "A user can" sentence is unchanged: it already covers approving at a terminal | owner, 2026-12-11 (MF-3 of `docs/specs/reviews/p2-planning-review-fixes-recheck.md`) |

### Checks after CH-055

| Command | Exit | Result |
|---|---|---|
| `uv run python tools/spec_check.py` | 0 | 1893 defined, 0 undefined; 396 ranges, 0 problems |
| `uv run python tools/doc_check.py decisions` | 0 | no problem |
| `uv run python tools/doc_check.py open-items` | 0 | listing |
| `uv run pytest -q --suite docs --suite config --suite pipeline` | 1 | 947 passed, 1 failed: `test_m0_order_of_work__RDM_210`, as expected |
