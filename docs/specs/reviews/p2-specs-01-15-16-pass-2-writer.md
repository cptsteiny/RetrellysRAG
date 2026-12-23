# Spec pass 2, writer: specs 01, 15 and 16 (M1 P2, units U15 to U18)

| | |
|---|---|
| Files edited | `docs/specs/01-data-model-and-provenance.md`, `docs/specs/15-security-and-privacy.md`, `docs/specs/16-roadmap.md` |
| Not edited | `docs/specs/03-ingestion.md` (another writer), `docs/changes.md`, the phase map, the RDM-201 snapshot |
| Status of the files | Left as they were (`approved`); each change carries an owner or coordinator decision already taken, or follows committed code |
| CH numbers | Placeholders `CH-B1` to `CH-B4` in the spec text, to be replaced by the coordinator |
| Not committed | As asked |

## Items and where they landed

| Item | Where | What |
|---|---|---|
| Spec 01 section 7.4 (pass-1 review F18, U16-F12) | 7.4, first paragraph | 7.2's last column names the *parts* of a native address; spec 03 section 8.3 names the key that holds each part and may add keys, but does not drop a part. Replaces "keys are those in the last column", which named prose, not keys |
| Spec 01 `cell_range` (U18-F4, coordinator's audit decision) | 7.4, new list | Placement `cell_range` set on table row-group chunks only; whole rows across every column in spreadsheet form; Excel: the sheet's own range from the table's origin in `native.cell_range` (`C5:E11` gives `C5:E6`, `C7:E8`); other tables: table-relative, column `A` and row 1 the table's first, header rows counted, Markdown delimiter row not; a split row's piece carries the row's range; rows counted on the unmasked text. Written as data-format prose beside the `table_id` form, not as a new DAT ID (see "Mapping" below); its test traces to ING-142 (`test_xlsx_row_group_cell_range_is_the_sheet_range__ING_142`) |
| Spec 01 section 7.2 (U17-F7, U6-F6, ING-147) | 7.2 table, "Table / figure id" column | EPUB `P` as HTML; CSV `Y` (the file is one table); Excel `Y` for each named table or the used range of a sheet with none (ING-147); Email `P` (HTML body) and Jupyter `P` (Markdown cells), as U6-F6's placed exit test requires |
| Spec 01 secret findings with tables (SEC-072, U18-T6) | 2.2, `secret finding` row | One row per secret per rule, at the earliest place, for a secret a table's readings mask at several places |
| `SkipReason.GENERATED` (ING-245) | none in specs 01, 15, 16 | Spec 01 lists no skip reasons; the list is spec 03's ING-022 (the other writer's file) |
| ING-246 notice code | none in specs 01, 15, 16 | Spec 01 lists only `DAT_*` codes; the code belongs in spec 03 (ING-246) and its error table |
| Spec 15 table masking (SEC-060, SEC-063, SEC-071, SEC-072) | New section 5.4 "Tables"; one sentence each in SEC-060, SEC-063, SEC-071, SEC-072 | The five readings (text; a multi-line CSV record on one line; header context, allowance 2 x tables' text + 64 Ki `[CAL]`, groups of at least 4 Ki `[CAL]`; header keyword keying only its own columns, whole word or whole name, the camel-case break; every place). Rows and cell places found in the unmasked text. Block-quoted Markdown tables, nested, at any indent, inside list items, read past their markers. The allow marker: a marked row is left out of readings 3 and 4, a keyword on a marked header row still keys its columns, the marker's text removed before the keyword test. Every place masked (`masking_findings`); grid, caption, summary and `native.columns` hide what the text hides |
| Spec 15 SEC-091 for Office (owner, 2026-12-21; U16-Z1, Z2; FB-U16i `3875f5e`) | SEC-091 | Rewritten: the XML options for XML, EPUB and Office parts; the HTML parser's options and why it has no entity option (pass-1 minor 7); no DTD in any Office member, scanned before `libxml2`; DOCTYPE in any case or other `<!` refused; UTF-16/32 only by byte order mark or first characters; the declared-encoding allow-list `[CAL]` exactly as committed: UTF-8, US-ASCII, ISO-8859-1 to -16, windows-1250 to -1254, -1256, -1257 and aliases; every multi-byte encoding and windows-1255 and -1258 refused; an unclosed declaration within 1,024 characters `[CAL]` refused; the scan's work charged and linear |
| `beautifulsoup4` | none | Neither spec 15 nor `supply-chain/register.toml` names it (grep); spec 03 already reads `lxml` (CH-128) |
| Spec 16, ING-181 `parts` (U15-D1) | Section 5 "Delivers"; map rows `ING 005-069` and `ING 181-311`; section 11.2 | The `regex` path rules of ING-181 are M2 with spec 08's scope work; exit test written in 11.2 as given |
| Spec 16, other clauses the audits place later | Same places | T37-1 and U15-F13: a user's `conflicts.scope_keys` reaches neither ING-181's scope hints nor ING-045's fingerprint until the `conflicts.*` keys register in M2 (spec 12 section 13); placed as an M2 part of ING-045 and ING-181 with the exit test from the kickoff. U15-F12 (M7, `has_tables` from a parser extra) is already covered by "ING-045's behaviour once an extra is installed". The U16 to U18 audits defer only to P2's close, which is still M1 |

## Mapping

The first draft had a new `DAT-127` (`cell_range`) and a new M2 exit criterion `RDM-123` with a
line under M2's "A user can". The suites then failed twice:

- `test_m1_phase_map_gives_every_m1_id_one_phase__RDM_203`: `DAT-127` in no phase of
  `docs/plans/2026-11-29-m1-phases.md`.
- `test_user_can_and_exit_criteria_match_snapshot__RDM_201`: a change to M2's "A user can" and
  exit criteria, which RDM-201 reserves to the owner.

Neither file was mine to edit, so the text changed: the `cell_range` rule is data-format prose in
7.4 (like the `table_id` form, tested through ING-142), and the ING-181 exit test sits in
section 11.2, as SEC-093's M7 exit test does in its own place. If the coordinator wants
`RDM-123` and the M2 "A user can" line, the owner agrees and the snapshot is updated.

## Checks

| Command | Exit | Result |
|---|---|---|
| `uv run python tools/spec_check.py` | 0 | 1,894 defined, no duplicates, nothing undefined; 396 ranges, 0 problems |
| `uv run python tools/doc_check.py decisions` | 0 | clean |
| `uv run python tools/doc_check.py open-items` | 0 | report only |
| `uv run python tools/trace_check.py --milestone M1 --report-only` | 0 | report only (790 untested M1 IDs, as P2 is in progress) |
| `uv run pytest -q --suite docs --suite config --suite pipeline` | 0 | `2935 passed in 49.08s` (with spec 03's uncommitted edits in the tree) |

## Open points

No open point was added to or removed from the three files. For the coordinator:

1. **Spec 03 must agree.** Its section 21 (milestones) should list ING-181's `regex` rules and a
   user's `conflicts.scope_keys` as M2 clauses (RDM-201 asks that the map and the owner spec's
   milestone section move together); ING-022 needs `generated` (ING-245); ING-246 needs its
   notice code; ING-142 can cite spec 01 section 7.4 for `cell_range`.
2. **Email and Jupyter tables.** Spec 01 7.2 now gives both `P`, as U6-F6's placed exit test
   (Task 21) requires. D-076 (c) names the formats carrying table structure without email or
   notebooks; the reading is that their HTML and Markdown content carries it. Tell the owner if
   that reading needs saying.
3. **M2 placement of regex rules** is the coordinator's audit decision inside the owner's
   2026-12-21 decision ("a later milestone, without a new question"); tell the owner at C3 with
   U15-L1.

## Proposed CH rows

| Row | Files | Change | Why |
|---|---|---|---|
| B1 | `docs/specs/01-data-model-and-provenance.md` (2.2 `secret finding`, 7.2, 7.4) | 7.4: the 7.2 column names parts and spec 03 names their keys; a placement's `cell_range` is set on table row-group chunks only, Excel in the sheet's own cells from the table's origin, other tables relative to the table (row 1 its first row), counted on the unmasked text. 7.2: table ids for EPUB, CSV, Email, Jupyter; Excel's used range. 2.2: one finding row per secret and rule in tables | U18-F4 (coordinator, `docs/plans/reviews/m1-p2-u18.md`); U17-F7 (`m1-p2-u17.md`); U6-F6 (kickoff); pass-1 review F18 and U16-F12; U18-T6 |
| B2 | `docs/specs/15-security-and-privacy.md` (new 5.4; SEC-060, SEC-063, SEC-071, SEC-072) | Table readings for the secret scan: header context, header keyword in its own column only (whole word or whole name), every place masked, cells placed in the unmasked text, block-quoted tables in list items, the allow marker's effect on header rows and keyword matching | Owner, 2026-12-19 (U18-T2, U18-W4); U18-D3, U18-S1, U18-W5, U18-W8, U18-Z2, U18-Z3, U18-Z5, U18-AA1 (`m1-p2-u18.md`); FB-U18d to FB-U18g reports |
| B3 | `docs/specs/15-security-and-privacy.md` (SEC-091) | The XML and HTML parser options stated per parser; no DTD in any Office member, found by a prolog scan before `libxml2`; declared encodings limited to an allow-list `[CAL]`; an unclosed declaration refused | Owner, 2026-12-21 (U16-Y1); U16-Z1, U16-Z2 and the prolog-scan invariant (`m1-p2-u16.md`); FB-U16i (`3875f5e`); pass-1 review minor 7 (`docs/specs/reviews/p2-spec03-rewrite-1-review.md`) |
| B4 | `docs/specs/16-roadmap.md` (section 5 "Delivers"; map rows `ING 005-069`, `ING 181-311`; section 11.2) | ING-181's `regex` path rules and a user's `conflicts.scope_keys` (ING-045, ING-181) are M2 parts, with spec 08's scope work and their exit test | Owner, 2026-12-21 (regex rules leave M1), U15-D1 (`m1-p2-u15.md`, audit of FB-U15i); T37-1, U15-F13 (kickoff) |

## Fix round

Review: `docs/specs/reviews/p2-specs-01-15-16-pass-2-review.md`, with its audit. The rows above
became CH-131 to CH-134. This round uses CH-143 to CH-146; CH-147 is not used. Nothing is
committed. No new requirement ID was added, so the phase map needed no new P2 rows beyond the
two M2 clauses.

### Findings and where they landed

| Finding | Where | What |
|---|---|---|
| F1 (must) | Spec 15, new section 6.1 "The Office prolog scan (SEC-091)" | The allow-list is the exact name list from `_DECLARABLE`, with the comparison rule: case ignored, `-`, `_` and white space removed. Any other name is refused, even an alias `libxml2` accepts (`LATIN-9`, `CP367`) |
| F2 (must) | 6.1, encodings table | UTF-8 and UTF-16 by byte order mark. UTF-16 without one only by `<?`. UTF-32 only by a first `<`. A UTF-32 byte order mark is not recognised, so the member is refused `malformed_xml`. A fixed UTF-16 or UTF-32 encoding ignores the declaration |
| F9 (code, FB-S3 `eed2728`) | 6.1, encodings table | After a UTF-8 byte order mark the declared encoding must be on the list (`prolog.codec in (None, "utf-8")`, checked against the committed code) |
| F3 (must) | SEC-063; 5.4 "The allow marker" | A marked row is left out of readings 3 and 4 only. A place in it that reading 5 ties to a secret found outside the row is still masked |
| F4 | Spec 15 section 5.4 (opening line) and 6.1 (opening line) | Each says it is the one statement of its rule and that spec 03 points to it. Anything only spec 03 said moved into 5.4: the `*` rule, and the grid, caption, summary and `native.columns` masking (new paragraph "Cells, caption and summary"). The section names stay stable: "5.4 Tables" and "SEC-091" (scan text in 6.1) |
| F5, F6 | Spec 16: map row `ING 181-311` and 11.2 point to ING-181's own M2 exit test. Phase map 5.2 (`docs/plans/2026-11-29-m1-phases.md`) gains two P2 rows: ING-181, `regex` rules (M2); ING-045 with ING-181, a user's `conflicts.scope_keys` (M2) | The exit test's wording for spec 03 is below |
| F7 | Spec 01 7.4 | The Excel parenthetical covers tables off. A new bullet covers the line-by-line fallback: every line of the block counted, blank lines included. That is what `_spans` and `_rows` number; the module docstring's "non-blank" holds only for which lines become chunks |
| F8 | Spec 01 7.4 ("tested under ING-142"); spec 15 5.4 ("tested under SEC-060, SEC-063, SEC-071, SEC-072 and ING-094"); 6.1 ("its tests are named SEC-091") | No new IDs |
| F10 | SEC-091 row and new 6.1 | The SEC-091 row keeps the parser options and the billion-laughs test. The prolog scan is a subsection under the same ID (so spec 03's pointer stays valid), with refusals as a list and encodings as a table |
| F11 | 5.4 reading 3, "Cost and failure" | The allowance counts only laid-out tables; the factor 2 and the 64 Ki are each `[CAL]`; the grouping is as the code does it (a row that fits while no group is open is read alone; a group is read once it holds max(header length, 4 Ki)). Cost: linear in the text plus the findings, the masked-run and finding pairs, and the places they add |
| F12 | Spec 01 7.2, header, open points | Email row: HTML body only when there is no plain-text part. Attachments' tables are new open point 3 (Task 21). D-076 is cited on the EPUB, Email, Jupyter and CSV rows and named in "Implements decisions" as D-076 (c) |
| Minor 1 | SEC-060 | "Reaches the body cells of its own columns and no other column's body cells" |
| Minor 2 | 5.4 reading 4 | The order as the code has it: camel break, then lower-case, then split. A character that only lower-cases to ASCII (the Kelvin sign) joins a word |
| Minor 3 | 5.4 reading 4 | The "whole name" clause is dropped. Examples: `API Key`, `apiKey` hold `api_key`; `APIKEY` holds `apikey` |
| Minor 4 | 5.4 reading 4 | "The keyword of the table's leftmost keyed column". A column two keyed cells cover takes the keyword of the one that starts further left |
| Minor 5 | SEC-091 | `python-docx` and `python-pptx` use their own parser with `resolve_entities=False` and keep `lxml`'s defaults for the other three. A change of those defaults is a SEC-091 matter |
| Minor 6 | 5.4 "Laid out" | Defined once; also covers the grid-size guard (`_placeable`: more cell entries than twice the text plus 64 Ki `[CAL]` makes readings 4 and 5 treat the table as not laid out) |
| Minor 7 | none | Information for the owner at C3, as before |
| Minor 8 | none | Spec 03's dated notes belong to spec 03's writer and reviewer |

### Exit test for ING-181 (for the spec 03 writer)

Proposed text for ING-181, in the form SEC-093 uses. The bounds are the values of the M1 work
that was removed in FB-U15j (kept at `b99a806`), as starting values:

> **M2 (exit test).** A path rule with a `regex` is checked when it is written and when its layer is loaded, and is refused with `CFG_VALUE_INVALID` unless all of these hold:
>
> - its pattern is at most 4,096 characters `[CAL]`;
> - it validates in at most 0.1 s `[CAL]`;
> - its `value` template refers only to groups the regex has, and its escapes are within U+10FFFF and are not surrogates.
>
> When matched:
>
> - every accepted rule matches a 4,096-character path `[CAL]` in at most 1 s `[CAL]`;
> - all rules of one list together are held to one per-path budget of 1 s `[CAL]`;
> - compiled rules kept by one process stay under 64 MiB `[CAL]`.
>
> Each form found in M1 is a regression case, each refused or held within these bounds:
>
> - U15-F2 and U15-F10;
> - U15-R1 and U15-R4;
> - U15-E1 to E5;
> - U15-G1 to G5;
> - U15-H1;
> - U15-J1 and J2;
> - U15-K1 and K2 (all in `docs/plans/reviews/m1-p2-u15.md`);
> - the backreference case `(.+)\1x` of F8 in `docs/specs/reviews/p2-spec03-rewrite-1-review.md`.
>
> A changed `conflicts.scope_keys` reaches the scope hints and changes a version's processing fingerprint (ING-045).

Notes for the spec 03 writer:

- **Left out of the list.** U15-R2 (dates) and U15-R3 (the plan's interface block) are not about regex rules. U15-K3 is a bounded validation cost that needed no action.
- **Open point 12.** It can say these bounds are what its design must meet or revise.

### Checks

| Command | Exit | Result |
|---|---|---|
| `uv run python tools/spec_check.py` | 0 | 1,894 defined, no duplicates, nothing undefined; 396 ranges, 0 problems |
| `uv run python tools/doc_check.py decisions` | 0 | clean |
| `uv run python tools/doc_check.py open-items` | 0 | report only; spec 01's new open point 3 listed |
| `uv run python tools/trace_check.py --milestone M1 --report-only` | 0 | 790 untested (P2 in progress) |
| `uv run pytest --suite docs --suite config --suite pipeline` | 0 | `2942 passed in 51.61s` (spec 03's writer's edits in the tree) |

### Proposed CH rows

| CH | Files | Change | Why |
|---|---|---|---|
| CH-143 | `docs/specs/01-data-model-and-provenance.md` (header, 7.2, 7.4, open points) | 7.4's `cell_range` adds the line-by-line fallback (every line counted) and the Excel tables-off case, and names ING-142 as its test. 7.2's Email row is limited to an HTML body with no plain-text part. D-076 (c) is cited on the four table-id rows and in the header. New open point 3: tables in an email's attachments (Task 21) | F7, F8, F12 of `docs/specs/reviews/p2-specs-01-15-16-pass-2-review.md` |
| CH-144 | `docs/specs/15-security-and-privacy.md` (SEC-060, SEC-063, SEC-071, 5.4) | 5.4 becomes the one statement of the table readings: "laid out" defined; the allowance and grouping as the code has them; the keyword test in the code's order; the leftmost keyword; the grid, caption, summary and `native.columns` masking with the `*` rule; cost linear in the text plus the findings. SEC-063: a marked row is left out of readings 3 and 4 only. SEC-060: the header keyword reaches only its own columns' body cells | F3, F4, F8, F11, minor 1 to 4 and 6 of the same review |
| CH-145 | `docs/specs/16-roadmap.md` (map row `ING 181-311`, 11.2); `docs/plans/2026-11-29-m1-phases.md` (5.2) | The M2 parts of ING-045 and ING-181 point to ING-181's own M2 exit test; the phase map lists both M2 clauses | F5, F6 of the same review |
| CH-146 | `docs/specs/15-security-and-privacy.md` (SEC-091, new 6.1) | SEC-091 keeps the parser options, with the libraries' own parser named. The prolog scan moves to 6.1 under SEC-091: refusals as a list; an encodings table (UTF-8 byte order mark: declaration must be on the list; UTF-16 by byte order mark or `<?`; UTF-32 by `<` only; a UTF-32 byte order mark refused); the exact list of declarable names and the comparison rule | F1, F2, F9 (FB-S3, `eed2728`), F10, minor 5 of the same review |
