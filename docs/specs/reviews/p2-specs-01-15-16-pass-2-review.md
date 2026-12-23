# Spec pass 2 review: specs 01, 15 and 16 (commit `ff30349`, CH-131 to CH-134)

| | |
|---|---|
| Files reviewed | `docs/specs/01-data-model-and-provenance.md` (2.2, 7.2, 7.4), `docs/specs/15-security-and-privacy.md` (SEC-060, SEC-063, SEC-071, SEC-072, 5.4, SEC-091), `docs/specs/16-roadmap.md` (section 5, map rows `ING 005-069` and `ING 181-311`, 11.2) |
| Checked against | Decision log; master spec (MST-126); spec 03 as of `6f59a61`; spec 12 section 13; `src/retrellysrag/ingest/tables.py`, `ingest/parsers/office.py`, `ingest/parsers/safe_lxml.py`, `ingest/parsers/epub.py`; the audits in `docs/plans/reviews/m1-p2-u15.md` to `u18.md`; the kickoff rows U6-F6, U15-D1, T37-1, U15-F13 |
| Writer's report | `docs/specs/reviews/p2-specs-01-15-16-pass-2-writer.md` |
| Result | 3 must-fix, 9 should-fix, 8 minor |

## Checks run

| Command | Exit | Result |
|---|---|---|
| `uv run python tools/spec_check.py` | 0 | no duplicates, nothing undefined, 0 range problems |
| `uv run python tools/doc_check.py decisions` | 0 | clean |
| `uv run python tools/doc_check.py open-items` | 0 | report only |
| `uv run python tools/trace_check.py --milestone M1 --report-only` | 0 | 790 untested M1 IDs (P2 in progress) |
| `uv run pytest -q --suite docs --suite config --suite pipeline` | 0 | `2939 passed` |

## Must fix

### F1 (must fix). SEC-091: "and their `libxml2` aliases" is not what the code allows

**Where.** SEC-091, the allow-list sentence. The same words are in spec 03 section 8.1, the "Office prolog" row ("and the aliases `libxml2` accepts for them").

**What is wrong.** The code does not accept every alias `libxml2` accepts. `office.py` `_DECLARABLE` is a fixed set of names, and `_declared_encoding_allowed` compares a name after removing `-`, `_` and white space and upper-casing it. The set holds `UTF8`; `USASCII`, `ASCII`, `ANSIX3.41968`, `ISO646US`, `US`; `ISO8859n` for n = 1 to 11 and 13 to 16; `LATIN1` to `LATIN8` and `LATIN10`; `L1` to `L8` and `L10`; `CYRILLIC`, `ARABIC`, `GREEK`, `HEBREW`; `IBM819`, `CP819`, `ISOIR100`, `CSISOLATIN1`; `WINDOWS125n` and `CP125n` for 1250 to 1254, 1256 and 1257. Names that `libxml2` accepts through its bundled libiconv are refused, for example `LATIN-9` (ISO-8859-15; `LATIN9` is not in the set, though `LATIN10` is), `ISO-IR-101`, `csISOLatin2`, `ISO_8859-1:1987`, `CP367`, `IBM367` and `csASCII`. A test written from the spec ("an honest member declaring `LATIN-9` parses") fails against the code. The code is on the safe side (it refuses too much, never too little). The spec is wrong, and the rule for comparing names is not stated at all.

**Fix.** In SEC-091, replace "and their `libxml2` aliases" with the rule as the code has it: "named by one of a fixed list of names, compared without regard to case, `-`, `_` and white space: `UTF-8`; `US-ASCII`, `ASCII`, `ANSI_X3.4-1968`, `ISO646-US`, `US`; `ISO-8859-n`; `LATINn` and `Ln` (n = 1 to 8 and 10); `CYRILLIC`, `ARABIC`, `GREEK`, `HEBREW`; `IBM819`, `CP819`, `ISO-IR-100`, `csISOLatin1`; `windows-125n` and `CP125n`. Any other name is refused, even an alias `libxml2` would accept." Keep `[CAL]` on the list. Alternatively, widen `_DECLARABLE` to libiconv's full alias table for these encodings (it would need the same per-name decoding test) and keep the spec's words. Either way, spec 03's row must say the same as SEC-091 (see F4).

### F2 (must fix). SEC-091: UTF-32 with a byte order mark is refused, not recognised; the UTF-8 byte order mark is left implicit

**Where.** SEC-091: "UTF-16 and UTF-32 are recognised only by a byte order mark or by the member's first characters, as `libxml2` finds them". Spec 03's "Office prolog" row says the same.

**What is wrong.** In the code, `_SIGNATURES` recognises UTF-32 only by its first character, `<` (`00 00 00 3C`, `3C 00 00 00`). A UTF-32 byte order mark is not recognised. `FF FE 00 00` matches the UTF-16-LE signature and decodes to U+0000, and `00 00 FE FF` decodes as Latin-1 to `\x00`. Either way the prolog does not start with `<`, so the member fails `malformed_xml`. The code comment confirms this: "`libxml2` reads no UTF-32 with a byte order mark; such a member starts with a byte that is not `<` and is refused". UTF-16 without a byte order mark is recognised only when its first characters are `<?` (`00 3C 00 3F`, `3C 00 3F 00`). The UTF-8 byte order mark also fixes the codec (`utf-8`, so `prolog.codec` is not `None`), and its declared encoding is not checked. The spec's definition of "read byte by byte" ("no byte order mark") covers this case, but only by implication. A test written from the spec ("a UTF-32 member with a byte order mark is read") fails.

**Fix.** Replace the sentence with: "A byte order mark fixes the encoding of UTF-8 and UTF-16. Without one, UTF-16 is recognised only when its first characters are `<?`, and UTF-32 only when its first character is `<`. A UTF-32 byte order mark is not recognised by `libxml2` and fails `malformed_xml`. When the encoding is fixed this way, a declared encoding is ignored, as `libxml2` ignores it." Make the same change in spec 03's row.

### F3 (must fix). SEC-063: "left out of the readings of section 5.4" contradicts 5.4 and the code

**Where.** SEC-063, the added sentence: "In a table, a row whose line holds the marker is left out of the readings of section 5.4".

**What is wrong.** Section 5.4's own paragraph on the allow marker says a marked row is left out of readings **3 and 4**. The code agrees with 5.4, not with SEC-063. `tables.py` checks `ALLOW_MARKER` only in `_keyword_lines` (reading 4) and in the header and body filters of `scan_with_table_context` (reading 3). `_secrets` (reading 5, every place) never checks the marker. So a merged cell, or a wide table's column name, that is masked outside a marked row is also masked inside it. That behaviour is right: owner invariant 1 of the U18 audit says "no cell character ... is in clear where the masked version text hides it". But SEC-063 as written says the opposite, and a test built from it would expect the marked row's place to stay in clear.

**Fix.** Reword SEC-063's sentence: "In a table, a row whose line holds the marker is left out of readings 3 and 4 of section 5.4. A place in it that reading 5 ties to a secret found outside the row is still masked." Add the second sentence to 5.4's "The allow marker" paragraph as well.

## Should fix

### F4 (should fix). Two files specify the same table scan and the same Office prolog scan

**Where.** Spec 15 section 5.4 against spec 03 section 7, **Tables in the scan**, items 1 to 6. SEC-091's Office DTD clause against spec 03 section 8.1's "Office prolog" row.

**What is wrong.** Spec 03 says "spec 15 (SEC-060, SEC-063) owns the detection rules this applies", then restates them. The two texts already differ:

| Point | Spec 15 | Spec 03 |
|---|---|---|
| What a keyword header cell keys | "its own columns (those it spans; ... the one that starts first)" | "its own column" |
| Cost | "linear in the tables' text" | "linear in the text plus the findings" |
| Mask test | not stated | "A `*` counts as a mask only where the unmasked text had no `*`" |
| Row with no place | read "after the table's first keyword" | read "after the keyword" |

The prolog scan text appears nearly word for word in both files, with the 1,024 `[CAL]` bound in each. That is two places to keep in step, and F1 and F2 now have to be fixed in both.

**Fix.** Make spec 15 the owner of both. Section 5.4 holds the readings, and SEC-091 holds the prolog scan. Then:

- Cut spec 03's **Tables in the scan** to one sentence: "Each table's text is scanned with the readings of spec 15, section 5.4; cells are placed in the unmasked text (ING-142)."
- Cut spec 03's "Office prolog" row to: "SEC-091's prolog scan; a refusal is `malformed_xml`."
- Move anything only spec 03 says (the `*` rule) into 5.4.

The coordinator decides this with spec 03's writer.

### F5 (should fix). The M2 parts' exit test has no traced home; 11.2's own rule is not met

**Where.** Spec 16 section 11.2, the ING-181 and ING-045 clause. Map rows `ING 005-069` and `ING 181-311`.

**What is wrong.**

- **11.2's rule is not met.** 11.2 opens: "A later part is exercised by its milestone's exit criteria, not by a second placement." M2's exit criteria (RDM-120 to RDM-122) say nothing about regex path rules or `conflicts.scope_keys`.
- **The trace check will not ask for the test.** The exit test exists only as prose in spec 16. ING-181 and ING-045 are placed in M1 and will have passing M1 tests, so `trace_check --milestone M2` will not ask for the M2 test.
- **The precedent is weaker than claimed.** SEC-093's M7 exit test sits inside SEC-093 itself, not only in spec 16.
- **The phase map is missing the clauses.** Section 5.2 of `docs/plans/2026-11-29-m1-phases.md` ("M1 requirements with a clause in a later milestone") lists neither clause. That section exists "so no test claims the later clause".

The writer reported why RDM-123 was dropped (the RDM-201 snapshot belongs to the owner).

**Fix.** Choose one:

- (a) At C3, bring RDM-123 ("regex path rules and user scope keys", with this exit test) to the owner, and update the RDM-201 snapshot.
- (b) Put the exit test into ING-181's own text in spec 03, as SEC-093 does ("M2 (exit test): ..."). Spec 16 then points to it.

In either case, add two rows to phase map 5.2: ING-181, "the `regex` path rules (M2)"; and ING-045 with ING-181, "a user's `conflicts.scope_keys` (M2)". Phase map 5.2 is the coordinator's file, not one of the three under review.

### F6 (should fix). Spec 16 11.2: the exit test is not testable as written

**Where.** 11.2: "a path rule with a `regex` is validated and matched with bounded time and memory ... every finding of the M1 review of these rules (U15-R1 to U15-K2 ...) is a regression case".

**What is wrong.**

- **"Bounded" has no bound.** Spec 03 open point 12 leaves the bounds to M2's design.
- **The ID range is ambiguous.** "U15-R1 to U15-K2" is not a range. The U15 re-review findings run R, E, G, H, J, K, so the letters are not in alphabetical order, and a reader cannot tell which IDs fall "between".

**Fix.** Write: "matched within the time and memory bounds that settle spec 03 open point 12, measured on a 4,096-character path `[CAL]`". Then list the findings by series: "the findings U15-R1 to R4, E1 to E5, G1 to G5, H1, J1, J2, K1 and K2 in `docs/plans/reviews/m1-p2-u15.md`, each refused or bounded". Use the same list in spec 03 open point 12.

### F7 (should fix). Spec 01 7.4: the `cell_range` rule leaves out the table read line by line, and the Excel rows when tables are off

**Where.** 7.4, the new list. Code: `tables.py` `_spans`, `_rows`, `cell_range`; `office.py` `_parse_xlsx`.

**What is wrong.** The list covers a table laid out one line per grid row (with the Markdown delimiter row left out) and a table of records. The code has a third case, set out in the module docstring and `_spans`: "A block whose lines do not fit either form is read line by line, each non-blank line a row: ... `cell_range` counts those lines". There, row numbers count text lines (a Markdown delimiter row may be counted) and can run past the grid's row count, while the columns still come from `grid.columns`. An engineer working only from the spec would number grid rows instead. Separately, the parenthetical "(a table, or a row outside named tables)" misses the case where `ingest.special.tables` is off: then every Excel row is a paragraph carrying its own `native.cell_range` (spec 03 8.3: "With `tables` off (ING-131) each row paragraph carries its table's keys").

**Fix.**

- Add a bullet: "When a table's text does not hold one line per grid row, each non-blank line of its block counts as a row, and the range counts those lines."
- Change the parenthetical to "(a table; a row outside named tables, or every row when `ingest.special.tables` is off)".

### F8 (should fix). Testable prose with no requirement ID: 7.4's `cell_range` rule and 5.4's readings

**Where.** Spec 01 7.4, the list. Spec 15 5.4, readings 1 to 5, "Where cells sit" and "The allow marker".

**What is wrong.** Both are testable rules with no ID of their own. The writer dropped DAT-127 because RDM-203 needs a phase for every M1 ID. The tests do trace to ING-142 and to SEC-060, SEC-063 and SEC-071, but nothing in either spec says so. A later edit to 7.4 or 5.4 cannot be checked against a named requirement.

**Fix.** Preferred: add DAT-127 (placement `cell_range`) and one SEC requirement for the table readings, and place both in phase P2 of the M1 phase map (the coordinator's file). If no new IDs are added, end 7.4's list with "Tested under ING-142", and end 5.4's first paragraph with "Tested under SEC-060, SEC-063, SEC-071 and ING-094".

### F9 (should fix). SEC-091: harden the check of a UTF-8 file's declared encoding, or test it

**Where.** SEC-091; `office.py` `_check_prolog` (`prolog.codec is None` guards the allow-list check).

**What is wrong.** After a UTF-8 byte order mark, the scan does not check the declared encoding. It relies on `libxml2` ignoring the declaration, which `libxml2` 2.12 and later do: the auto-detected encoding wins, with a warning. Older `libxml2` releases switched to a declared encoding when the input was native UTF-8. `lxml>=6.2.1,<7` ships wheels with a recent `libxml2`, but a source build or a distribution's `lxml` can link the system library. No test covers "UTF-8 byte order mark plus a declared JOHAB, with the processing-instruction trick". The JOHAB case in `REFUSED_PROLOGS` has no byte order mark.

**Fix.** Either (a) apply the allow-list to a declaration after a UTF-8 byte order mark too (one condition, `prolog.codec in (None, "utf-8")`), and say in SEC-091 that a UTF-8 member's declaration must also be on the list; or (b) keep the code as it is and add that case to `REFUSED_PROLOGS`, or to a passing case that proves `libxml2` reads UTF-8. Option (a) is simpler and costs an honest file nothing.

### F10 (should fix). SEC-091 is one table cell of about 400 words

**Where.** SEC-091.

**What is wrong.** It holds three separate rules: the parser options, the HTML parser, and the Office prolog scan with its encodings. A reader cannot find the allow-list or the 1,024 bound without reading the whole cell.

**Fix.** Keep SEC-091 for the parser options and the billion-laughs test. Move "No DTD in Office files" to its own requirement, with a three-row table:

| Start of the member | Encoding used | Declared encoding |
|---|---|---|
| byte order mark | the mark's encoding | ignored |
| UTF-16 or UTF-32 found by its first characters | that encoding | ignored |
| anything else | read byte by byte | must be on the list |

A new ID needs a phase-map row (see F8).

### F11 (should fix). 5.4: the cost and allowance sentences do not match the code

**Where.** Section 5.4, reading 3 and the last paragraph.

**What is wrong.**

1. **Cost.** "The readings beyond the text cost time and memory linear in the tables' text." The code's own bound (`_secrets` docstring) is linear in the text plus the findings, plus the pairs of a hidden run and a finding over it, plus the places those add. Spec 03 item 6 says "the text plus the findings".
2. **Which tables count towards the allowance.** The allowance is "twice the tables' text plus 64 Ki", but `budget` adds up only the tables that have a layout (`layout is not None`).
3. **Rows after the allowance is passed.** "Past it the remaining body rows go in groups" is not quite what happens. Once a group has been written out, a later short row is still read on its own line if it fits within the allowance (`if not group and spent + cost <= budget`). This changes nothing for safety.
4. **The factor 2 is unmarked.** It is part of the threshold but carries no mark.

**Fix.**

- Cost: "time and memory linear in the text plus the findings (ING-103)".
- Allowance: "twice the text of the tables laid out one line per row, plus 64 Ki characters `[CAL]` (both terms `[CAL]`)".
- Grouping: "a body row that would pass the allowance starts a group; groups hold at least ...".

### F12 (should fix). Spec 01 7.2: the Email row is wider than spec 03, and D-076 (c) is not cited

**Where.** 7.2, the Email and Jupyter rows and the header "Implements decisions".

**What is wrong.**

- **The Email row is broader than the parser.** Spec 03 8.3 reads an email's HTML body only "if no plain part". The new row says "tables of an HTML body", which suggests every HTML body.
- **Attachments are not addressed.** Spec 03 reads attachments one level deep. The row does not say whether a table in an attached `.docx`, `.xlsx` or `.html` counts.
- **The decision is not cited.** The new `P` and `Y` entries for EPUB, CSV, Email and Jupyter carry out D-076 (c) ("on for every format that carries table structure"). They cite only CH-131, and D-076 is missing from the header.

**Fix.**

- Email row: "P: tables of the HTML body when the message has no plain-text part, through the HTML parser". Add one sentence on attachments' tables, or an open point in spec 01 or 03 until Task 21 settles it.
- Cite "(D-076; CH-131)" on the four rows, and add D-076 to "Implements decisions".

## Minor

1. **SEC-060's added sentence goes too far.** "a keyword in a column's header cell reaches that column's cells and only those" is not true of reading 1: the header line itself is a line, so a header keyword also reaches the other header cells on it. Write: "reaches the body cells of its own columns and no other column's body cells".
2. **Keyword test against the code.** 5.4 says "every character that is not an ASCII letter or digit separates words". `_header_keyword` lower-cases before it splits, so a non-ASCII letter that lower-cases to ASCII joins a word: the Kelvin sign U+212A becomes `k`, and `TOKEN` holds `token`. This can only cause extra masking. Either split before lower-casing in code, or say "after lower-casing" in the spec.
3. **"Or its whole name (`APIKEY`)" adds nothing.** Every keyword in the list is one word once `_` splits words (`apikey` is itself a keyword), so a whole name that matches is already "one of its words". Drop the clause, or give an example the word rule would miss.
4. **"The table's first keyword" is ambiguous.** In reading 4, `_keyword_lines` uses `keyed.words[0]`, the keyword of the leftmost keyed column. Write "the keyword of its leftmost keyed column".
5. **The library parsers' options.** SEC-091 says every Office part is read "with `lxml`'s XML parser with `resolve_entities=False`, `no_network=True`, `load_dtd=False` and `huge_tree=False`". `python-docx` and `python-pptx` parse with their own `oxml_parser` (`resolve_entities=False`, `remove_blank_text=True`). The other three values hold only because they are `lxml`'s defaults. Say so ("the libraries' own parsers keep `lxml`'s defaults for the other three"), so a change of library default is seen as a SEC-091 matter.
6. **Readability of 5.4.** "A cell stands on as many lines as it has places" and "whose text holds one place per grid row" are hard to follow. Define once: "a table is *laid out* when its text holds one line per grid row (ING-142)", then use "laid out".
7. **D-076 (c) for Email and Jupyter.** The writer's reading is sound. D-076 (c) turns tables on "for every format that carries table structure"; an HTML body and Markdown cells carry it, and their tables pass through the HTML and Markdown parsers that the list names. This stays inside the decision. As the writer proposes, tell the owner at C3 as information; no new decision is needed.
8. **Outside these files: dated owner notes in spec 03.** Spec 03 (`6f59a61`) carries dated notes inline, such as "(owner, 2026-12-21)" in the Office prolog row and "(owner, 2026-12-19)" in **Tables in the scan**. These break the in-place rule ("no dates ... in the text"). Pass this to spec 03's reviewer.

## Checked and found sound

- **7.4 `cell_range` against `tables.py`.**
  - Set only by `chunk_table`; `placement_for` leaves it null elsewhere (`drafts.py`).
  - Whole rows across `grid.columns`, in `A1` form.
  - An Excel table uses its origin from `native.cell_range` (`sheet_origin`); the parser writes the clipped box with `get_column_letter`, without `$`.
  - The `C5:E11` example gives `C5:E6`, matching `test_xlsx_row_group_cell_range_is_the_sheet_range__ING_142`.
  - Other tables are relative to the table: header rows counted, the Markdown delimiter row dropped by `_markdown_lines`.
  - Rows come from `_rows(blocks, unmasked, grid)`.
  - A split row's pieces share one row.
- **Secret findings.** Spec 01 2.2, SEC-072 and spec 03 ING-094 agree: one row per secret and rule, at the earliest place that rule found it (`_secrets` groups by `(root, rule_id)` and takes the first member by start).
- **SEC-091 against `office.py` and `safe_lxml.py`.**
  - XML and HTML parser options match `xml_parser`, `html_parser` and `_SEC_091`.
  - Every Office member passes through `_opened`, so `_check_prolog` runs before `libxml2`.
  - The DOCTYPE check ignores case.
  - Any `<!` other than `<!--` is refused, and so is any non-space text in the prolog.
  - The declaration must close within `_MAX_DECLARATION = 1_024` characters, marked `[CAL]` in code and spec.
  - Windows-1255 and windows-1258 and every multi-byte encoding are refused.
  - The scan's work is charged and linear in the member.
- **5.4 against `tables.py`.**
  - Readings 2 to 5 match the code: the multi-line CSV record read on one line; header context and its allowance (`_CONTEXT_SLACK` 64 Ki and `_GROUP_ROWS` 4 Ki, `[CAL]` in both places); a header keyword keys only its own columns, the owner's 2026-12-19 decision; every place.
  - Block-quote markers are read past (`_QUOTE`), and the allow marker's text is removed before the keyword test.
  - A scan error propagates as `ING_SCAN_FAILED`.
- **Owner decisions.** The decisions of 2026-12-19 (keyword header context in its own column only), 2026-12-21 (no DTD in Office members) and 2026-12-21 (regex path rules move from M1 to M2) are carried, and nothing in the decision log contradicts them.
- **Spec 16's M2 placements are justified by their sources.**
  - Regex rules: owner, 2026-12-21, and the U15-D1 kickoff row.
  - `conflicts.scope_keys`: T37-1 and U15-F13, with spec 12 section 13 registering `conflicts.*` in M2. MST-126, also named in T37-1, needs no `parts` mark: spec 03 section 4 holds the fingerprint inputs, and ING-045 carries them.
  - Each part has a milestone (M2) and an exit test, subject to F5 and F6.
  - Spec 03 section 21 (`6f59a61`) agrees with all three places in spec 16.
- **Headers and change rows.** Headers read `2026-12-22 (CH-NNN)`. CH-131 to CH-134 are in `docs/changes.md`. No dated history or settled open point was added to the three files.

Not ready: 3 must-fix findings

## Audit

All findings confirmed against the code; every must-fix is spec text that misstates code that is right.

| Finding | Outcome |
|---|---|
| F1, F2, F3 (must) | Fix the text: SEC-091 states the exact name list and the comparison rule, UTF-32 only by a first `<`, UTF-16 without BOM only by `<?`, a UTF-32 BOM refused; SEC-063 names readings 3 and 4 only. |
| F4 | Spec 15 owns the table readings (5.4) and the Office prolog scan (SEC-091); spec 03 points to them (with spec 03 review F1, F5). |
| F5, F6 | The exit test moves into ING-181 itself (as SEC-093 does), so the M2 trace check asks for it, with named `[CAL]` bounds and the explicit list of U15 findings; no new RDM row, so no owner question. The phase map's section 5.2 gains both M2 clauses. |
| F7, F8, F10, F11, F12 | Fix the text (fallback counts in `cell_range`; IDs or a cited requirement for the testable prose; SEC-091 split into rows; 5.4 cost sentences to match the code; Email row matches spec 03, D-076 cited). |
| F9 | Fix in code: after a UTF-8 byte order mark the declared encoding is checked against the allow-list too, with a test (batch FB-S3). |
| Minor 1 to 8 | Fix the text; minor 8 is spec 03 review F3. |
