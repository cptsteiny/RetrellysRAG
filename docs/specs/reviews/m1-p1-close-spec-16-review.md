# Review: spec 16 change of CH-015 (2026-12-06)

Scope: `git diff` of `docs/specs/16-roadmap.md`, `tests/docs/test_roadmap_rules.py`, `tests/docs/roadmap_snapshot.json`.

Checks run: `uv run python tools/spec_check.py` exit 0 (0 problems, M1 count 1,018); `uv run pytest -q tests/docs/test_roadmap_rules.py` exit 0 (14 passed).

## Findings

### Must fix

None.

### Should fix

1. **`docs/plans/2026-11-20-m0-foundation.md` line 158 (living document).** It still names `test_parts_rows_listed_in_open_points__RDM_003` and says the IDs "appear in spec 16 open point 6". The test is renamed and reads section 11.2, and open point 6 is gone. docs/README.md (Citations) requires a living document that cites a removed point to cite what now holds the answer. CH-015 says the plan's RDM-003 line was updated, but only the table row at line 1364 was. Fix: change line 158 to `test_parts_rows_listed_in_section_11_2__RDM_003` and "names IDs that appear in spec 16 section 11.2". This is outside `docs/specs`, so it does not break your citation check there.

2. **RDM-003 wording (minor).** "Every placement that differs ... is listed under 'Open points'" now has an empty section. This is correct as written and a placement that differs would be added there. The settled placements (MST-083 and MST-201 at M0, TIR-007 and QRY-077 first parts at M1, ESC-100 time part) keep their reason only in map notes. MST-083 and MST-201 now point to "API-010 to API-036, spec 10 section 19", which is enough. ESC-100 says "time in M3, money in M4" (lost the units and `time_s` detail, MOD-064; acceptable because spec 06 section 20 holds it). No change needed; noted for the record.

## Checks asked for

| Check | Result |
|---|---|
| No placement changed except MOD-252's parts note | Pass. Map-row changes are note text only: MST-083, MST-201 (open-point citation replaced), TIR-007, QRY-077 (citation dropped), STO 341-349 (adds "authorizer guard (STO-348)"), MOD-252 (adds `parts`). No milestone, From or To value changed. spec_check shows M1 1,018 and a clean partition. |
| 11.2 list equals the former open point 6 list plus MOD-252 | Pass. Compared item by item; the text is identical and MOD-252 is appended with its note. The "`worker` command" sentence of old point 6 is dropped; the M0 "A user can" line and MST-034 to 039 (M1, "worker command") already hold it. |
| Every `parts` map row is listed | Pass. 41 `parts` rows. 38 are matched by ID; the other three (`ESC 023-044`, `API 183-999`, `OPS 136-179`) are listed as "the rows ..." and the test accepts that form. |
| RDM-141 agrees with OPS-064 (spec 13) and spec 12's key | Pass. OPS-064 (line 135) and spec 13 line 453 give 0.01 USD `[CAL]` for `budgets.ledger.tolerance_usd`; spec 12 line 496 lists the key at 0.01. RDM-141 now cites the key and OPS-064 with no open point. |
| RDM-102 agrees with spec 11 PLG-905, PLG-906, PLG-912 | Pass. PLG-905 and PLG-906 have an M0 part A; PLG-912 says "A test that checks several behaviours (PLG-905, PLG-906) has parts" and gives the M0 parts. The new wording "M0 parts of PLG-905 and PLG-906 (placed as PLG-912 says)" matches spec 11's M0 row (line 464). PLG-912 is no longer listed as a thing with an M0 part, correct since it is the placement rule. |
| Open-points section and RDM-003 follow docs/README.md | Pass. "None. (Numbers 1 to 15 were used; they are not reused.)" matches the form of spec 00 line 615 and the "Settling" and "Numbering" rules. Header `Last changed` reads `2026-12-06 (CH-015)`; CH-015 row exists and names the files. The M0 "Delivers" and M1 "Delivers" paragraphs drop the open-point citations in place with no history. |
| No citation of removed points 6, 7, 11, 12, 13, 15 in `docs/specs` | Pass. Remaining hits ("open point 11" in spec 05 QRY-064; "open point 13/15" in spec 02 STO-093, STO-280, STO-281; "open point 6/7" in spec 02) refer to those specs' own open points, not spec 16's. No spec cites "spec 16 open point N" for a removed N. Outside specs: only the M0 plan line 158 (finding 1) and `docs/prompts/kickoff-owner-questions.md`, a record that keeps old citations. |
| Snapshot | Pass. Only `RDM-102` (M0) and `RDM-141` (M4) exit hashes changed; no `user_can` hash changed; test passes. |
| Test change | Pass. Renamed to `..._section_11_2__RDM_003`, reads 11.2 through `_section(text, "### 11.2", "## 12.")`, keeps the RDM-003 ID. The variable is still named `item6` (cosmetic). |

Ready for approval (0 must-fix findings; 2 should-fix, of which only finding 1 needs an edit, in the M0 plan).
