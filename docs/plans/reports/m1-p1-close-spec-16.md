# Report: spec 16 carry of the M1 P1 close open-question sweep (CH-015)

Source: `docs/plans/reviews/m1-p1-open-questions.md`, "Carry details for Q-23 to Q-30",
spec 16 items 1 to 7, rows Q-22 to Q-29 and Q-32, and the owner's answers (D-1 A, D-2 A,
STO-348 added). File changed: `docs/specs/16-roadmap.md` (767 lines before, 766 after). Status stays
`approved`.

## Items

| Item | Line | What changed |
|---|---|---|
| Header | 6 | Last changed `2026-12-06 (CH-015)` |
| 1. RDM-003 | 32 | Ends "...with the reading followed; every requirement delivered in parts is listed in section 11.2." |
| 2. Section 11.2 | 713 to 717 | New, after 11.1's script and before "## 12." (line 719): the given sentence, then the open point 6 list unchanged plus MOD-252 |
| 2. Need, from, met by | 756 | "Section 11, section 11.2, RDM-001, RDM-002, RDM-006" |
| 3. `MST 083`, `MST 201` | 276, 290 | "(with API-010 to API-036, spec 10 section 19)" in place of "(open point 13)" |
| 3. `TIR 007` | 346 | "; open point 11" dropped |
| 3. `QRY 077` | 390 | "; open point 12" dropped |
| 3. `MOD 252` | 488 | "packaging (parts: `cryptography` is M3; the Anthropic and OpenAI SDKs and `keyring` are M4)", in the map's "(parts: X is Mn)" form |
| 3. `STO 341-349` | 325 | Ends "...(STO-347, D-110); authorizer guard (STO-348)" |
| 4. Section 3 Delivers | 48 | "(MST-083, MST-201)" |
| 4. Section 4 Delivers | 73 | "(TIR-007, first part)" and "QRY-077 first part)" |
| 5. RDM-141 | 168 | "...within 0.01 USD `[CAL]` (key `budgets.ledger.tolerance_usd`, OPS-064), and `doctor` flags a larger difference (OPS-064)." |
| 6. RDM-102 | 58 | "...and the M0 parts of PLG-905 and PLG-906 (placed as PLG-912 says) pass against test-only tools on Windows, macOS and Linux." Checked against spec 11: PLG-905 and PLG-906 have parts A (M0), B (M1), C (M4, PLG-905 only); PLG-912 is the placement rule |
| 7. Open points | 766 | Points 6, 7, 11, 12, 13, 15 removed; reads "None. (Numbers 1 to 15 were used; they are not reused.)" |

No other citation of spec 16's own open points remains in the file (grep for "open point"
outside "spec NN open point" finds none).

## Final 11.2 ID list

DAT-003, STO-053, STO-061, STO-143, STO-166, STO-195, STO-197, STO-198, STO-230, STO-252,
STO-253, STO-255, STO-257, STO-279, STO-280, STO-281, SEC-301 (its clause for bundled runtime
libraries is M1), CFG-053 (its relative-redirect clause is M1, STO-344), CFG-057 (its
`RETRELLYSRAG_DEFAULT_PROVIDER` clause is M4), STO-151, STO-153, STO-320, ING-032, ING-043,
ING-061, COR-063, COR-084, TIR-007, TIR-062, TIR-090 to TIR-100, TIR-105, TIR-275, QRY-040,
QRY-077, QRY-078, the rows `ESC 023-044`, ESC-100, ESC-180 to ESC-182, MST-089, API-071 to
API-098, API-100, API-101, API-180 to API-182, the rows `API 183-999`, OPS-039, OPS-088,
OPS-089, the rows `OPS 136-179`, SEC-112, SEC-116, PLG-265 (row `PLG 215-267`), PLG-903,
PLG-905, PLG-906, CFG-900, CFG-903, CFG-906, MOD-252 (`cryptography` is M3; the Anthropic and
OpenAI SDKs and `keyring` are M4).

It is one paragraph: section 11.2 runs from "### 11.2" to "## 12.", as carry item 8 expects.

## Checks

| Command | Exit | Result |
|---|---|---|
| `uv run python tools/spec_check.py` | 0 | 1,893 defined, 0 undefined, 396 ranges, 0 problems; M1: 1,018 |
| `uv run python tools/doc_check.py decisions` | 0 | No problem |
| `uv run python tools/doc_check.py open-items` (spec 16 lines) | 0 | Spec 16 lists nothing |
| `uv run pytest -q tests/docs tests/tools` | 1 | 331 passed, 3 failed, all expected: RDM-003's test still reads open point 6 (carry item 8); the RDM-201 snapshot (RDM-102, RDM-141; carry item 9); RDM-203, STO-348 in no phase of the phase map (another file's carry) |

## Other files citing the removed points

- `docs/prompts/kickoff-m1-tier1-end-to-end.md` line 154: the deferred row for these points (remove when done).
- `docs/plans/2026-11-20-m0-foundation.md` line 158: "spec 16 open point 6"; frozen plan text, the CH row resolves it.
- `tests/docs/test_roadmap_rules.py`: reads open point 6 (carry item 8, coordinator).
- Records (reviews, `kickoff-owner-questions.md`) keep their citations.
