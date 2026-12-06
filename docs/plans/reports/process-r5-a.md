# Process audit R5, group a: in-place clean-up of specs 00, 01, 03, 08, 09, 15

CH: CH-004. Files: `docs/specs/00-master-spec.md`, `01-data-model-and-provenance.md`,
`03-ingestion.md`, `08-conflict-resolution.md`, `09-models-and-providers.md`,
`15-security-and-privacy.md`. Documentation only; no requirement ID or meaning changed.

## Open points removed

| Spec | No. | Question | Answer now in |
|---|---|---|---|
| 00 | 1 | An eighth conflict type | master 8.4 table of conflict types; spec 08 section 5 (D-089) |
| 00 | 2 | T4 escalates automatically | master 6.3 `cpu-heavy` row (D-092); OPS section 4 step 1 |
| 00 | 3 | Contributing tier per item | master 8.1 and 8.2 (compact per corpus, expanded per item) (D-080); QRY-093 |
| 01 | 2 | Interfaces needed from other specs | DAT-222 now cites OPS-190 to OPS-196; the other interfaces are in STO-150 to STO-153, STO-060, STO-114, CFL-102, ING-144, ING-111 |
| 03 | 3 | Readings of D-037 | ING-001, ING-131, ING-144 (D-076) |
| 08 | 7 | When a ruling expires | CFL-138 (D-087) |
| 08 | 8 | `strict` against D-013 and D-015 | CFL-117, CFL-160, section 10.1 (D-088) |
| 08 | 9 | An eighth conflict type | section 5 (D-089) |
| 09 | 4 | Signing key custody | MOD-108 (D-065) |
| 09 | 5 | Start of a long local bulk run | MOD-005 (D-092, D-099) |
| 09 | 6 | Automatic swap under `backfill = upgrade` | MOD-158 (D-097) |
| 09 | 7 | Vision through host-delegated work | MOD-034 (D-097) |
| 09 | 8 | Facts to check (licences, prices) | section 2.1 licence text, MOD-252, MOD-220 |
| 09 | 9 | Rollback and a retired space | MOD-160 (STO-118, STO-124) |
| 15 | 1 | Meaning of "text" in D-039 | 9.1 (text-bearing includes figure images), 9.2 step 4, SEC-173 (D-059) |
| 15 | 2 | Two additions beyond D-039 | 9.2 step 8 (`--deny`), SEC-178 `privacy.cloud_policy` (D-060) |
| 15 | 4 | Fields the master spec lacked | MST-203, API-062, API-063 |
| 15 | 5 | Storage of findings and scan facts | DAT-060, DAT-061, `secret_findings`, MST-126 |
| 15 | 6 | Release signing key custody | SEC-307, MOD-108 (D-065) |
| 15 | 10 | Poisoning heuristic | SEC-320 (D-064) |
| 15 | 11 | Pending-approval kind and `status` | 9.2 steps 7 and 8, OPS-088 |
| 15 | 13 | Licences of transitive dependencies | SEC-301 (D-045) |
| 15 | 14 | CLI envelope at a pseudo-terminal | SEC-023 (D-061) |

Open points kept (current question only): spec 01 no. 1; spec 03 nos. 1 and 2; spec 08 nos. 1 to 6; spec 09
nos. 1 to 3; spec 15 nos. 7, 9, 12, 15. Spec 00 now reads "None. (Numbers 1 to 3 were used; they are not
reused.)".

Trimmed to the current question: spec 01 no. 1, spec 03 no. 1 (now only the Ruby, PHP and Kotlin wheels),
spec 09 no. 1 (the settled share-alike sentence removed), spec 15 nos. 7 and 15.

## Carried

- Spec 03, section 6.1 (new paragraph; from open point 1): "The HTTP client is picked from the dependency
  lock. It is a client the model-provider SDKs already install: `httpx2` (BSD-3-Clause), which uses
  `truststore` (MIT) (research 09). An unmodified, unvendored MPL-2.0 package on the owner-approved list
  (`certifi`, `tqdm`) is allowed; the deny list of ING-122 is unchanged (D-045)."
- Spec 09, MOD-005 (from open point 5): "With an estimate above `budgets.consent.cpu_heavy_ask_minutes` it
  asks first (master 6.3, D-092); otherwise it starts unless deferred. It is never refused (D-099)."
- Spec 09, section 11 NLI row (from open point 1): "the model stays the default, its `training_data_note`
  discloses this (MOD-172), and the legal question goes to the review recommended before commercial
  distribution (D-046)."
- Spec 15, SEC-320 (from open point 10): "No requirement flags a new document as a possible poisoning attempt;
  this is revisited once the query log of M3 can show high-traffic queries (D-064)."
- Spec 08, CFL-117: now states that a `lower_trust` claim stays in the ranked evidence in `auto` and in
  `strict` (CFL-160, D-088). The old text said `strict` lists it in `withheld`, which contradicted CFL-160
  and 10.1. Meaning follows the decision log (D-088).

Citations changed inside my files: spec 03 ING-001 and spec 08 section 5 and CFL-117 now cite D-076, D-089
and CFL-160 / D-088 instead of an open point; spec 01 DAT-222 cites OPS-190 to OPS-196; spec 15 SEC-178
cites D-060.

## Citations elsewhere

Living files outside my group that cite a removed open point:

| File:line | Cites | Should cite |
|---|---|---|
| `docs/specs/02-storage.md:266` (STO-114) | spec 01 open point 2 | OPS-190 to OPS-196 for compaction on request, or cite nothing |
| `docs/specs/02-storage.md:600` | spec 01 open point 2 (index epoch) | MST-123, STO-150 to STO-153 |
| `docs/specs/02-storage.md:601` | spec 01 open point 2 | DAT-072, STO-060 |
| `docs/specs/02-storage.md:602` | spec 01 open point 2 | DAT-170, STO-114, STO-140 |
| `docs/specs/13-operations.md:510` | Spec 01, open point 2; DAT-222 | DAT-222 only |
| `docs/specs/16-roadmap.md:703-704` | spec 15 open point 10 | SEC-320 (D-064) |

Records keep their old citations: `docs/prompts/kickoff-owner-questions.md`, `docs/prompts/review-pass-findings.md`,
`docs/prompts/macos-move-audit.md`. Citations of kept open points (spec 08 nos. 2, 4, 5; spec 09 nos. 2, 3; spec 15 no. 7)
are unchanged and still valid.

## Other notes

- Spec 15 section 21, "Needed from others, and where it is met": "The items below are not yet in the owning
  specs; each is listed with its exact wording in `docs/prompts/review-fix-report-15.md`." This looks stale
  and history-like, and I could not verify each row without running checks. I did not change it.
- Spec 15 section 23 row for spec 13 cites "Spec 13, section 4 step 2, open point 1". That is spec 13's open point
  and outside my group.
- Spec 08 open point 1 and spec 09 open point 1 both state CPU latency of `nli` is unmeasured. This is
  consistent, not a conflict.
- Dates remain where they name when a source was read (spec 09 section 2.1, MOD-220, MOD-252; spec 00
  section 12 notice). They are evidence dates, not history, so I left them.
- Header "Implements decisions" lists were extended where the body cites a decision the header did not
  name: spec 01 (D-030, D-101); spec 03 (D-010, D-022, D-033, D-038, D-041); spec 08 (D-028, D-041);
  spec 09 (D-022, D-026, D-041, D-092); spec 15 (D-041, D-060, D-074). I found these by reading the citations,
  not by running `doc_check.py`.

## Checks

The Bash tool was not available in this session, so none of the six commands could be run. I checked by
reading: every decision the body cites is in the header (listed above), no requirement row or ID changed, no
configuration or error table was touched, and no `[LIT]` or `[CAL]` marker changed. The coordinator must run:

- `uv run python tools/spec_check.py`
- `uv run python tools/doc_check.py decisions`
- `uv run python tools/doc_check.py open-items | grep` for my six files
- `uv run pytest -q tests/docs tests/tools tests/model tests/config tests/test_milestone_scope.py`
- `uv run python tools/trace_check.py --milestone M0`
- `uv run python tools/trace_check.py --milestone M1 --phase P1 --phase-map docs/plans/2026-11-29-m1-phases.md`

## Proposed CH row

| CH-004 | 2026-12-05 | `docs/specs/00-master-spec.md`, `01-data-model-and-provenance.md`, `03-ingestion.md`, `08-conflict-resolution.md`, `09-models-and-providers.md`, `15-security-and-privacy.md` | One-time in-place clean-up: settled open points removed with their answers in the body (00: 1 to 3; 01: 2; 03: 3, and 1 narrowed; 08: 7 to 9; 09: 4 to 9; 15: 1, 2, 4, 5, 6, 10, 11, 13, 14); five carries (spec 03 6.1, MOD-005, spec 09 NLI row, SEC-320, CFL-117); decision headers completed | owner, 2026-12-05; process audit R5 |
