# Process audit R5: citations of removed open points, and the reports' small notes

CH: CH-008 (proposed below). Inputs: `process-r5-a.md`, `process-r5-b-spec02.md`,
`process-r5-c.md`, `process-r5-d.md`. No requirement ID, meaning, code or behaviour changed.

## Citations repointed

| File:line | Old | New |
|---|---|---|
| `docs/specs/02-storage.md:266` (STO-114) | on request (spec 01 open point 2) | on request (`rebuild` with `compact` true, section 18) |
| `docs/specs/02-storage.md:305` (STO-140) | `storage_ref` (spec 01 open point 2) | `storage_ref` (spec 01 section 2.2) |
| `docs/specs/02-storage.md:600` | From: Spec 01 open point 2; Met by: Section 11 | From: Spec 01; MST-123; Met by: Section 11 (STO-150 to STO-153) |
| `docs/specs/02-storage.md:601` | Spec 01 open point 2 | Spec 01, DAT-072 |
| `docs/specs/02-storage.md:602` | Spec 01 open point 2 | Spec 01, DAT-170 and section 2.2 |
| `docs/specs/02-storage.md:626` | Spec 06, open point 1 | Spec 06, section 3.1 |
| `docs/specs/05-query-pipeline.md:466` | (spec 16 open point 9) | (D-095 (c)); header gains D-095 (c) |
| `docs/specs/07-corpora-and-subscriptions.md:567` | (spec 16 open point 14) | (D-095 (a)); header gains D-095 (a) |
| `docs/specs/09-models-and-providers.md:236` | (MOD-158, open point 6) | (MOD-158, D-097) |
| `docs/specs/15-security-and-privacy.md:90` (SEC-022) | this limit is PLG-323's and is open point 14 | this limit is PLG-323's; SEC-023 narrows it (D-061) |
| `docs/specs/15-security-and-privacy.md:201` (SEC-124) | custody and rotation are spec 09's open point 4 | custody and rotation follow MOD-108 (D-065) |
| `docs/specs/15-security-and-privacy.md:370` (SEC-102) | **Export (decides spec 13, open point 1).** | **Export (spec 13, OPS-107).** |
| `docs/specs/15-security-and-privacy.md` section 23 | Spec 13, section 4 step 2, open point 1 | Spec 13, section 4 step 2; OPS-034, OPS-107 |
| `docs/specs/16-roadmap.md:65` | (spec 02 open point 6) | (STO-111, STO-193; spec 02 open point 6) — point 6 still holds the mapped-file part |
| `docs/specs/16-roadmap.md:90` | (spec 02 open point 6) | (spec 02 section 6; STO-111) |
| `docs/plans/m0-lessons.md:18` | spec 02 section 19.1 | STO-344 to STO-346 (spec 02) |
| `src/retrellysrag/storage/durable.py:3-4` (docstring) | (macOS audit T2, spec 02 open point 10 (e)) | (macOS audit T2; STO-140, STO-113) |
| `tests/platform/test_durable.py:1` (docstring) | STO-140, spec 02 open point 10 (c) and (e) | STO-140, STO-113; spec 02 open point 10 (c) |
| `tests/platform/test_counter_probe.py:3` (docstring) | STO-111 and spec 02 open point 6 | STO-111 |
| `tests/support/counter_proc.py:1` (docstring) | spec 02 open point 6 | STO-111 |
| `tests/storage/test_reopen_after_crash.py:822` (comment) | the kill test (spec 02 open point 10 (c)) | the kill test (STO-341) |
| `.claude/skills/sweep-open-questions/SKILL.md:61` | ("spec 02 open point 20") | ("spec NN open point M") — the example named a removed point |

Already repointed before this pass (reports' rows found correct): spec 05 section 21 (STO-300), spec 07
lines 113 and 571 (STO-151), spec 11 (STO-019), spec 12 (CFG-041), spec 13 (DAT-222 only), spec 16
section 12 (SEC-320) and section 15 (ESC-184).

Left as they are:
- `docs/plans/2026-11-20-m0-foundation.md:82` "(CFG-046; spec 12 open point 5 confirmed)": finished
  plan; it already cites CFG-046 and says the point was confirmed, so it does not mislead. Lines 158,
  293, 325, 525, 1146 and 1382 are task text of a finished plan.
- Citations of points that still exist: spec 02 nos. 6 (a), 8, 10 (a), 10 (c), 13, 15, 19, 21; spec 04
  nos. 9, 13, 14; spec 05 no. 11; spec 08 nos. 2 to 4; spec 09 nos. 1, 2; spec 10 no. 17; spec 11 nos.
  1, 5, 10, 18; spec 12 no. 9; spec 14 no. 4; spec 15 no. 7; spec 16 nos. 6, 11 to 13, 15 (including
  `src/.../ingest/commit.py`, `propagate.py`, `tiers/indexing.py`, `storage/usage.py`,
  `tests/storage/test_vecfile.py`, `test_paths.py`, `test_usage.py`, `m0-lessons.md` lines 46, 47, 50).
- `tests/tools/test_doc_check.py:89`: a fixture string, not a citation.
- RDM-141 (`docs/specs/16-roadmap.md:152`) and spec 16 open point 15: unchanged (hashed row).
- The M1 kickoff, P1 plan and phase map: another agent's files (report b's rows for them not applied).

## Small notes fixed

| File:line | Fix |
|---|---|
| `docs/specs/05-query-pipeline.md:457-458` | "QRY-077 for ..." moved inside the M1 and M2 rows' last cell |
| `docs/specs/06-escalation-and-diagnostics.md:411-412` | Joined rows split: "Interleaving ..." and "Trial coverage; trial maximum" |
| `docs/specs/02-storage.md:441` | Blank line added before the heading of section 16 |
| `docs/specs/14-evaluation-and-telemetry.md:482` | Same defect found by a scan of every spec: blank line added before section 14's heading |
| `docs/specs/15-security-and-privacy.md:467-474` | Section 21: the stale "not yet in the owning specs" text and its pointer to `docs/prompts/review-fix-report-15.md` removed. Each row was checked against the owning spec. Still not stated there: spec 03 and spec 14 creating files through `private_dir`/`private_file` (spec 03's temporary copy of an original; spec 14's `evals/` reports; spec 14 already covers `logs/queries.db`), and in spec 09 the standing instruction in prompt templates (SEC-017) and `check_model_files` before each load covering `spacy-package` (SEC-116). Those two rows stay under "Needed from others and not yet stated there"; every other item moved to "Needed from others and already met" with the place that meets it |

"Last changed" set to `2026-12-06 (CH-008)` in specs 02, 05, 06, 07, 09, 14, 15 and 16.

## Checks

| Check | Result |
|---|---|
| `uv run python tools/spec_check.py` | exit 0 |
| `uv run python tools/doc_check.py decisions` | exit 1 at first (05:466 and 07:567 cite D-095, headers did not name it); headers fixed; exit 0 |
| `uv run python tools/doc_check.py open-items \| grep -ci settled` | 0 |
| `uv run ruff check --no-cache` | exit 0 |
| `uv run ruff format --check` | exit 0 (256 files already formatted) |
| `uv run pytest -q tests/docs tests/tools tests/model tests/config tests/test_milestone_scope.py` | exit 0, 608 passed |

## Proposed CH-008 row

| CH-008 | 2026-12-06 | `docs/specs/02-storage.md`, `05-query-pipeline.md`, `06-escalation-and-diagnostics.md`, `07-corpora-and-subscriptions.md`, `09-models-and-providers.md`, `14-evaluation-and-telemetry.md`, `15-security-and-privacy.md`, `16-roadmap.md`; `docs/plans/m0-lessons.md`; `.claude/skills/sweep-open-questions/SKILL.md`; comments in `src/retrellysrag/storage/durable.py`, `tests/platform/test_durable.py`, `tests/platform/test_counter_probe.py`, `tests/support/counter_proc.py`, `tests/storage/test_reopen_after_crash.py` | Citations of open points removed in CH-004 to CH-007 repointed to the requirement, section or decision that holds the answer (spec 01 no. 2, spec 02 nos. 6 (settled parts) and 10 (c) crash part, (e), spec 06 no. 1, spec 09 nos. 4 and 6, spec 13 no. 1, spec 15 no. 14, spec 16 nos. 9 and 14; spec 02 section 19.1); D-095 added to the headers of specs 05 and 07; table defects fixed (spec 05 section 19, spec 06 section 18, blank lines before spec 02 section 16 and spec 14 section 14); spec 15 section 21 restated: needs already met listed with where, two still unmet (SEC-220 in specs 03 and 14; SEC-017 and load-time `check_model_files` in spec 09) | owner, 2026-12-05; process audit R5 (`docs/plans/reports/process-r5-a.md` to `process-r5-d.md`) |
