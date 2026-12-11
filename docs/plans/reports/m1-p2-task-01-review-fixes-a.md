# M1 P2 planning: review fixes A (specs 00, 03, 01)

Fixes for `docs/specs/reviews/03-01-p2-planning-clarifications.md` (M-1 to M-3, S-1 to
S-19) and the owner's decisions on ING-251 and ING-352 (2026-12-10). Files changed:
`docs/specs/00-master-spec.md`, `docs/specs/03-ingestion.md`,
`docs/specs/01-data-model-and-provenance.md`. "Last changed" of all three reads
`2026-12-10 (CH-050)`. Nothing committed.

## What changed, per finding

| Finding | Change |
|---|---|
| M-1 | MST-126 lists "the ingestion settings that change stored output (spec 03 section 4)" among the inputs and says "Spec 03 section 4 fixes its bytes (D-114)". D-114 added to the master header's "Implements decisions". |
| M-2 | Spec 03 section 4: a slot table gives each slot's exact JSON value. `parser_name`, `parser_version`: strings of the ING-100 registry entry. `toggles`: every `ingest.special.*` key, each value resolved to `"on"`, `"off"` or (`ocr`) `"force"`; `ocr` and `formulas` are `"off"` when set off or when the needed extra (OCR extra; a formula-providing parser) is missing (ING-132), else `auto` is `"on"`. `chunker_version`: ING-207 string. `sizing_tokenizer`: `<name>@<sha256>`; the `chars4` counter, which has no file, is `chars4` (detail the dispatch did not name; MOD-075 creates such corpora). `secret_rules_fingerprint`: defined in section 4 (below). `injection_rules_version`: SEC-045 string. Added a number rule: integers as JSON integers, floats in the shortest round-trip form with `.0` for whole values, even when configured as a whole number (the fixed-bytes aim needs it). ING-045 now says toggles are resolved, so installing an extra or enabling a toggle "flags every version; among them the documents it would improve" (also S-4), and carries the golden-vector test clause; the inputs are listed under **Golden vector** in section 4, the hex is left to the test. ING-093's skip key is "the `secret_rules_fingerprint` of section 4". |
| M-3 | ING-295 rewritten: a batch is the documents of one record checkpoint (`record:<b>`, every 50 `[CAL]`); per-document stage spans go in that checkpoint's detail (STO-162); the final report (STO-168) holds per-batch aggregates for every batch (per stage: count, total, maximum) and the per-document spans of only the last 20 `[CAL]` batches; ING-001's test reads spans from the checkpoint detail (`unit_detail`). |
| ING-251 (owner) | (1) held re-embed jobs: append to this run's held job of the space while it holds at most 5,000 `[CAL]` ids after the append (a code constant, not a setting), else `enqueue_in` a new `embed` job started `paused`, `pause_reason = 'deferred'`, parameters `fingerprint` and `reembed_chunk_ids` (JSON integers, `chunk_seq`), cost class `free` until the release; last job id per space kept in memory, a new one after a resume. (2) release at the end of the run in one lease-holder transaction: per space, estimate = ids in every held re-embed job of the corpus + chunks wanting a vector (STO-105), times stored time per chunk (MOD-064, TIR-061); the end-of-run `embed` job and every held job take the class of that total (`free` at most 5 minutes `[CAL]`, else `cpu-heavy`); `free` released; `cpu-heavy` through TIR-007, released with a notice within `budgets.consent.cpu_heavy_ask_minutes`, else pause reason `consent` and consent requested (D-092); includes jobs of an earlier failed or cancelled run; old vector serves until release. (3) unchanged. |
| ING-352 (owner) | The streak rule now says the job ends `failed` with `ING_DOCUMENT_FAILED`; committed documents stay committed; held re-embed jobs stay held until the next run's release (ING-251); a new `sync` resumes from the checkpoints. |
| S-1 | OCR row split: `ingest.ocr.min_chars_per_page` applies to `pdf`; `ingest.ocr.engine`, `.min_confidence` apply to `pdf`, `image`. |
| S-2 | Column renamed "Applies to"; its values defined (formats of ING-100, `all`, formats whose parser has a capability, versions of `git_file` sources); the git row reads "versions of `git_file` sources". |
| S-3 | Sentence added: the `options` table, keys and "Applies to" cells, is part of the encoding; a change marks every affected version `stale_processing` and is reviewed as a change to D-114's encoding. "(section 2.1)" now "(spec 12, section 2.1)". |
| S-4 | ING-045 as above. |
| S-5 | Section 21's later-phase paragraph replaced by one pointer: "Clauses tested in a later M1 phase are listed in the M1 phase map, section 5.1." |
| S-6 | ING-115 cites "(spec 12, section 13)". |
| S-7 | The `tmp/` rule moved to ING-060 for every mode ("stays in the corpus directory's `tmp/` until the scan of step 3 has passed and is moved to its content-addressed name only then"); ING-093 keeps "a skipped document's copy is deleted from `tmp/`". |
| S-8 | ING-292: causes are "a locked file, a permission or I/O error while reading the file, a fetch error"; after the retries the document fails with `ING_FILE_UNREADABLE` (or `ING_URL_FETCH_FAILED`); ING-063's one re-queue uses the same end-of-run queue and does not count against `ingest.retries` (said in ING-063 too). |
| S-9 | Covered by the owner's ING-352 decision (keep the rule; state what failure leaves). |
| S-10 | ING-274: `expiry_pass` has cost class `free`, priority `background`; the pass time is `corpus_meta.last_expiry_pass`; the check is registered in the lease's `on_acquire` hook list (`WorkerLease.on_acquire`, spec 02). Section 18: `document_remove` job is cost class `free`, priority `normal`. |
| S-11 | ING-017: a `file` root or `ingest` call naming a path inside the data home or a corpus directory is refused with `ING_SOURCE_INVALID`; inside a `folder` or `git` root such paths are skipped silently and not counted; paths compare after resolution, by file identity (ING-012). The `ingest` tool's error list names the new case. |
| S-12 | ING-019's parenthetical now covers full case folding joining names the file system keeps apart (`ß`, `ss`). |
| Section 22 | Row 02 lists the `dead_letters` columns `content_sha256` and `processing_fingerprint`, `ingest_skips`, `corpus_meta.last_expiry_pass`, and also STO-160 (`enqueue_in`, `append_in`, held start), STO-162 detail and the `on_acquire` hook list. |
| S-13 | Spec 01 Windows cell: Chromium writes `ReferrerUrl`/`HostUrl` only when its augmented zone identifier is on; Firefox's writes and "Windows 10 1703" marked "(research 13, secondary)". macOS: "Chromium, and Safari by Chromium's account (research 13, secondary), with the URL first and the referrer second". Linux: "no longer write them (research 13, secondary)". |
| S-14 | The "not verified" paragraph now lists: `FileNotFoundError` for an absent stream; `ENOATTR`/`ENODATA`; the refusing-file-system errors. It says the M1 native tests of DAT-031 on the three CI systems confirm the first two on each system, and the third is tested by injection since the runners cannot produce such a file system. |
| S-15 | Rule (a): the read table's "No metadata present" column adds Windows `OSError` `winerror` 123 (`ERROR_INVALID_NAME`, a volume without streams), macOS `ENOTSUP`, Linux `ENOTSUP`/`EOPNOTSUPP` (tmpfs before 6.6, many NFS, SMB, FUSE mounts); a sentence states the rule; DAT-031's "no metadata present" names it. |
| S-16 | Value rule 1: BOM dropped, section and keys case-insensitive, whitespace stripped, first occurrence wins. Rule 3: set when bytes were read, malformed included; not set by a value skipped under rule 4. Rule 6: outcome "no metadata present" (also in DAT-031). |
| S-17 | No spec edit (as instructed). |
| S-18 | "written by the program that downloaded the file (on Windows sometimes through the system's Attachment Services), so most files have none." |
| S-19 | Blank line restored before `## 5. Originals`. |

Requirement IDs touched: MST-126; ING-017, ING-019, ING-045, ING-060, ING-063, ING-093,
ING-115, ING-251, ING-274, ING-292, ING-295, ING-352; DAT-031. No ID added, removed or
renumbered. No open point added or removed.

## Not applied as written, and why

- **"P2's native tests"** (spec 01): written as "the M1 native tests of DAT-031", because
  S-5's point holds for every spec body: phase names belong to the phase map.
- **Windows stream-less error** (S-15 rule (a) said "once verified"): taken as
  `ERROR_INVALID_NAME` (`winerror` 123), the likely error per research 13 §3.1, and listed
  as unverified. If it is wrong, files on such a volume count as failed lookups; nothing is
  stored wrongly.
- **Golden vector placement**: the clause sits in ING-045 (the section 4 requirement the
  plan already traces) rather than a new ID, to avoid a new trace row mid-planning.

## The `secret_rules_fingerprint` definition (spec 03 section 4)

The full lowercase hex SHA-256 of the UTF-8 bytes of the compact JSON array
`["secret_rules", rules_version, allowlist, disabled, extra]`, written as D-101 writes
identifiers (D-114):

| Element | JSON value |
|---|---|
| `rules_version` | String: the version of `security/secret_rules.toml`, the value stored as `secret_rules_version` (SEC-073). |
| `allowlist` | Array: entries of `ingest.secrets.allowlist` (SEC-063) in configured order, each an object with exactly the keys `path_glob`, `regex`, `rule`, `value_sha256`, an unset key written as `null` (as D-103), set values as configured strings; `reason` left out (it changes no finding). |
| `disabled` | Array: rule ids of `ingest.secrets.rules.disabled`, sorted, each once. |
| `extra` | Array: rules of `ingest.secrets.rules.extra` in configured order, each an object with exactly `group`, `id`, `regex`, an absent `group` as `null`. |

## Notes for the coordinator

- The other writer should make SEC-064 and `ingest_skips.rules_fingerprint` cite "the
  `secret_rules_fingerprint` of spec 03 section 4"; spec 03 now names it that way.
- Held re-embed jobs share `pause_reason = 'deferred'` with ING-290's user-deferred
  starts. If a user `resume` (OPS-015) of a held job before the release is to be refused
  or allowed, spec 02/13 should say so; I did not change it.
- The plan's choice 9 and tests (`test_rule_fingerprint_covers_every_input__SEC_064`,
  Task 27's fingerprint tests) should add the golden vector and the "reason does not
  change it" clause.

## Proposed CH-050 row

| Files | Change | Why |
|---|---|---|
| `docs/specs/00-master-spec.md`, `docs/specs/03-ingestion.md`, `docs/specs/01-data-model-and-provenance.md` | MST-126 names the ingestion settings that change stored output (spec 03 section 4). Spec 03: section 4 fixes each processing-fingerprint slot's JSON (resolved toggles, `<name>@<sha256>` tokenizer, number forms), defines `secret_rules_fingerprint` and a golden vector (ING-045); the `options` table's column is "Applies to", the OCR row split, and the table declared part of the encoding; ING-093's skip key names it; ING-251 holds re-embed jobs and releases them at the end of the run, classed by the total estimate under TIR-007; ING-352 states what a failed streak leaves; ING-295's batch is a record checkpoint with spans in its detail and bounded spans in the report; ING-017, ING-019, ING-060, ING-063, ING-115, ING-274, ING-292, section 18's `document_remove` and section 22 clarified; section 21's phase paragraph replaced by a pointer. Spec 01: secondary claims marked; a file system that refuses the metadata kind is "no metadata present"; the unverified errors listed; value rules 1, 3 and 6 made exact; S-18 wording; a blank line. | `docs/specs/reviews/03-01-p2-planning-clarifications.md` M-1 to M-3, S-1 to S-8, S-10 to S-16, S-18, S-19; D-114; ING-251 and ING-352 (S-9): owner, 2026-12-10 |

## Checks

| Command | Exit | Result |
|---|---|---|
| `uv run python tools/spec_check.py` | 0 | 1893 defined, no duplicates, none undefined, 0 range problems |
| `uv run python tools/doc_check.py decisions` | 1 | Only spec 04 lines 211 (D-092) and 219 (D-058): the other writer's file. Spec 03's own three (D-092, D-101, D-103) were fixed by naming them in its header. |
| `uv run python tools/doc_check.py open-items` | 0 | |
| `uv run pytest -q --suite docs --suite config --suite pipeline` | 1 | 947 passed, 1 failed: `test_m0_order_of_work__RDM_210` (the P2 plan is a draft), expected |
