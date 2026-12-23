# Review: spec 03, pass 2 (commit 6f59a61, CH-135 to CH-141)

| | |
|---|---|
| File | `docs/specs/03-ingestion.md` at 6f59a61 (`Last changed` 2026-12-22 (CH-141), status `approved`) |
| Diff | `git show 6f59a61 -- docs/specs/03-ingestion.md` |
| Sources checked | decision log (D-006, D-030, D-037, D-076, D-101, D-103, D-108, D-114); master spec (MST-064, MST-066, MST-102, MST-124 to MST-127, MST-202); spec 01 sections 2.2, 7.2, 7.4 (CH-131); spec 15 section 5.4, SEC-072, SEC-091 (CH-132, CH-133); spec 16 section 5, map row `ING 181-311`, section 11.2 (CH-134); spec 08 CFL-015, CFL-019; spec 12 section 5.3; pass 1 review `p2-spec03-rewrite-1-review.md` (F1 to F21, minors); audits of `m1-p2-u15.md` to `u18.md`; writer's report `p2-spec03-pass-2-writer.md` |
| Code checked (committed) | `ingest/fingerprint.py`, `metadata.py`, `codechunk.py`, `parse_child.py`, `parse_pool.py`, `tables.py`, `formats.py`, `sniff.py`, `parsers/office.py`, `html.py`, `safe_lxml.py`, `epub.py`, `csv.py`, `markdown.py`, `code.py`, `pdf.py`; `config/keys_ingest.py`, `config/registry.py`; tests `tests/ingest/test_fingerprint.py`, `tests/ingest/parsers/test_office.py` (ING-333) |
| Known, not a finding | `ING_GRAMMAR_MISSING` is not yet in ING-352's row; `SkipReason.GENERATED` is not yet in `sniff.py` (the same code batch; tracked in the kickoff's Task 22 row) |

## Checks

| Command | Exit | Result |
|---|---|---|
| `uv run python tools/spec_check.py` | 0 | 1,894 IDs, no duplicates, none undefined; 396 ranges, no problems |
| `uv run python tools/doc_check.py decisions` | 0 | clean |
| `uv run python tools/doc_check.py open-items` | 0 | lists spec 03 open points 5, 6, 8 to 13 |
| `uv run python tools/trace_check.py --milestone M1 --report-only` | 0 | report only |
| `uv run pytest -q --suite docs --suite config --suite pipeline` | 0 | 2,935 passed |

## Summary

| Severity | Count |
|---|---|
| must fix | 2 |
| should fix | 9 |
| minor | 9 |

Every pass-1 finding is resolved or has fallen away (table at the end). Most numbers match the
code: the fingerprint's golden hashes (`tests/ingest/test_fingerprint.py`), the parse limits
(`MAX_TABLE_CELLS`, `MAX_DOCUMENT_CHARS`, `MAX_DOCUMENT_POSITIONS`, `MAX_DOCUMENT_WORK`,
`MAX_ROW_CELLS`, `MAX_LIBRARY_NODES`, `MAX_PACKAGE_PARTS`, `MAX_RELATIONSHIPS`,
`MAX_FORMAT_CODE`, `_MAX_DECLARATION`), the HTML limits (`MAX_ATTRIBUTES`,
`MAX_START_TAG_CHARS`, `OFFSCREEN_PX`, spans), the CSV grid, the front-matter limits, the output
budget and the memory limit (`ANSWER_LIMIT_BYTES`, `MEMORY_CAP_MULTIPLE`, `HELD_MEMORY_BYTES`,
`MEMORY_POLL_S`, `DEFAULT_MEMORY_LIMIT_BYTES`), `CHILD_CAUSES`, `SYNTAX_MAX_BYTES`,
`GENERATED_LINE_CHARS`, `ATTEMPTS`, the PDF date grammar (`_PDF_DATE_RE`), the tag limits, the
refusal texts of `keys_ingest.py` (the "not a table" row's `list of values` comes from the
registry's type check before the validator), the parser version strings and the `lxml`
`unknown` fallback. The owner decisions named in the brief are respected: regex path rules
leave M1; no DTD in any Office member; a header keyword keys only its own column; code files
over the size bound take the fallback.

The two must-fix findings: the table-scan keyword rule in section 7 says something narrower
than spec 15 and the code (F1), and the float form's description gives the wrong bytes for a
zero value that the registry accepts (F2).

## Must fix

### F1 (must fix): **Tables in the scan**, point 3: the keyword rule contradicts spec 15 section 5.4 and the code

- **Where.** Section 7, **Tables in the scan**, point 3: "A header cell that holds a keyword of the `secret.assigned` list as a whole word or as the whole column name keys its own column".
- **What is wrong.**
  1. Spec 15, section 5.4, reading 4 (CH-132), which owns the rule, says a cell holds a keyword when the keyword is "one of its words, a run of its words joined by `_` (`API Key` holds `api_key`), or its whole name (`APIKEY`)". The code does the same: `tables.py` `_header_keyword` joins the words with `_` and looks for `_<keyword>_`. Its docstring lists `API Key` and `apiKey` as holding a keyword. Spec 03's rule uses its own word breaks (every non-alphanumeric character separates words). Under that rule `api_key` can never be "a whole word", and `API Key` is not the whole name `api_key`. So a test written from spec 03 expects `API Key` and `apiKey` to key no column. It fails on the code and disagrees with spec 15.
  2. Spec 03 also leaves out three things spec 15 states. A header cell keys every column it spans, and when two keyed cells cover one column, the one that starts first wins. The header rows of a keyed column are read too. A row with no known place is read after the table's *first* keyword, where spec 03 says only "the keyword".
  3. Point 6 gives the cost as "linear in the text plus the findings". Spec 15 says "linear in the tables' text". The two statements bound different things.
  4. The section restates a rule that another spec owns (review check 3: overlap). The drift above is the result.
- **Fix.** Replace points 2 to 4 and 6 with a pointer, and keep only what spec 03 owns. For example: "The version text is scanned with the table readings of spec 15, section 5.4 (header context, header keyword, a record on one line, every place), with each cell placed as ING-142 lays the rows out in the unmasked text (a Markdown row read past block-quote markers at any indent inside a list item). A `*` counts as a mask only where the unmasked text had no `*` (ING-144)." If the points stay in spec 03, copy reading 4's keyword test, its span rule and "the table's first keyword" word for word, and take point 6's bound from spec 15.

### F2 (must fix): section 4, the float form gives the wrong bytes for `0.0`

- **Where.** Section 4, **Processing fingerprint**: "positional from 1e-4 up to below 1e16 with `.0` for a whole value (...), and otherwise in exponent form with a sign and at least two exponent digits".
- **What is wrong.** Python's `repr` (and `json.dumps`) writes `0.0` for zero, and `-0.0` for negative zero. Neither value lies "from 1e-4 up", so the description puts them in exponent form (`0e+00`), which Python never writes. The registry accepts zero for `ingest.pdf.heading_size_ratio` and `ingest.secrets.entropy.base64_min` and `.hex_min` (each `minimum=0`). A minimum check of `value >= 0` also lets `-0.0` through. `ingest.ocr.min_confidence` (0 to 1, in `options` from M1 at its default) will accept zero once registered. The sentence claims "the bytes are fixed for every value a float key accepts", and D-114 freezes them. An implementer following the description, in any language, writes other bytes for a valid setting.
- **Fix.** Say "positional when the magnitude is zero or from 1e-4 up to below 1e16 (`0.0`, `1.0`, `1.15`, `0.0001`, `9999999999999998.0`; negative zero is `-0.0`)", or refuse `-0.0` at write. Add `0.0` (and `-0.0`, if it is not refused) to the golden table with their hashes. The test needs one more row.

## Should fix

### F3 (should fix): pass 2 put dated owner citations into the body

- **Where.** Line 246 (Tables in the scan, point 3: "(owner, 2026-12-19)"); line 273 (Office prolog: "(owner, 2026-12-21)"); line 429 (ING-144: "(owner, 2026-12-19; CH-140)"); line 510 (Path rules: "owner, 2026-12-21"); line 721 (section 21: "(owner, 2026-12-21; CH-135)"); line 562 (section 12, step 1: "(measured; owner)").
- **What is wrong.** `.claude/rules/specs.md`: "where a reader needs the reason, end the sentence or row with `(CH-NNN)` or `(D-NNN)`. No dates, reviewer names or narrative in the text." The previous version had none of these, and no other spec file has them (`grep 'owner, 2026'` over `docs/specs/*.md` finds only spec 03). The CH rows already record who decided and when.
- **Fix.** Replace each with its CH number: CH-140 (lines 246, 429), CH-138 (273), CH-135 (510, 721), CH-139 (562).

### F4 (should fix): status `approved` rests on coordinator choices that the owner has not been asked to approve

- **Where.** Header, status `approved`; writer's report, item 6.
- **What is wrong.** Under `.claude/rules/specs.md`, a change during implementation stays `approved` when it "carries a decision the owner agreed to, or clarifies something inside an approved decision". Any other change in substance sets the status to `in review`. Several pass-2 changes are coordinator decisions, not owner decisions. Each changes stated behaviour:
  - an Office table over `MAX_TABLE_CELLS` is dropped with a warning instead of failing the document (U16-R6, "reported to the owner at C3");
  - the Word paragraph style replaces the table level rather than toggling it (U16-S5);
  - the positional `table_too_large` labels (U16-S7);
  - which off-screen HTML forms count as hidden, with the unit set (U17-R5, U17-S5);
  - the per-line PDF reading frame (U16 audit, "PDF direction").
- **Fix.** The coordinator records each one as a clarification inside D-037, D-076 or ING-095's approved scope, and tells the owner at the next check-in. Otherwise set the status to `in review` (and update `docs/specs/README.md`) until the owner approves.

### F5 (should fix): the **Office prolog** row duplicates SEC-091

- **Where.** Section 8.1, **Parse limits**, row "Office prolog"; spec 15 SEC-091, **No DTD in Office files** (CH-133).
- **What is wrong.** The two texts state the same rule: no DTD, the allowed prolog content, UTF-16 and UTF-32 detection, the declared-encoding allow-list, the 1,024-character declaration bound, and the charge to the work counter. They agree today. Two owners of one rule drift apart, as F1 shows for the table scan.
- **Fix.** Keep the rule in SEC-091, the hostile-file requirement. Shorten the row to: "Office prolog: every member a parser or a library reads is scanned before `libxml2` reads it, as SEC-091 states (no DTD, declared encodings on its allow-list); a refusal fails with cause `malformed_xml`, and the scan is charged to the work counter."

### F6 (should fix): the skip reason `generated` has no stated effect on an existing source or on the acquired copy

- **Where.** ING-022, ING-245, section 12 step 1.
- **What is wrong.** Every other reason in ING-022 ("a file with no parser") is decided at discovery. `generated` is decided by the code parser in the parse child, after acquisition (step 2) has written a temporary copy. The spec does not say:
  1. whether the copy in `tmp/` is deleted, as ING-093 says for `skip` mode;
  2. what happens when an active source's file becomes generated (`changed`): does the previous version stay current, as ING-093 says for `skipped_secret`, or is the source removed;
  3. that ING-022's opening sentence does not fit this reason.

  An engineer has to decide all three.
- **Fix.** Add to ING-245: "The acquired copy is deleted from `tmp/` and nothing of the version is stored. If the file was a current source, the previous version stays current and the run report lists the file `generated`. A later sync reads it again, since no skip record is kept." In ING-022, say "A file with no parser, or one its parser refuses as generated (ING-245), is skipped, never failed".

### F7 (should fix): the CSV delimiter rule is not testable as written

- **Where.** Section 8.3, CSV row: "the delimiter is the one of `,`, tab, `;` and `|` that splits the first records most evenly". This text is new in this pass.
- **What is wrong.** "Most evenly" and "the first records" leave the sample size, the score and the tie-break to the engineer. `csv.py` `_delimiter` reads the first 30 lines. A candidate whose first record has fewer than two fields is passed over. The score is (number of records with the first record's field count, that count), and the highest wins. A tie goes to the earlier candidate in the order `,`, tab, `;`, `|`. With no candidate, the delimiter is `,`. A `.tsv` extension does not force tab.
- **Fix.** State that rule, with the 30-line sample marked `[CAL]`.

### F8 (should fix): Email and Jupyter tables against the fingerprint's "Applies to"

- **Where.** Section 4, `options` row `ingest.tables.wide_columns`, `.summary_rows` ("formats whose parser has the `has_tables` capability (ING-100)"); spec 01 section 7.2 (CH-131): Email "P: tables of an HTML body, through the HTML parser", Jupyter "P: tables of Markdown cells, through the Markdown parser"; `formats.py`: `eml`, `msg` and `ipynb` declare no `has_tables`.
- **What is wrong.** Under spec 01, an email's HTML body and a notebook's Markdown cells give table blocks. Their text depends on `ingest.tables.wide_columns`, and their summary on `.summary_rows`. Neither key is in those versions' fingerprint, so changing the setting leaves them unmarked: the gap D-114 was made to close. Spec 03 itself never says whether those formats give tables (9.1's `tables` row omits them; so does D-076 (c)).
- **Fix.** Decide and state it. Either Email and Jupyter declare `has_tables` in ING-100 (and 9.1's `tables` row names them), or their tables are read as paragraphs and spec 01's 7.2 cells change back to `-` (a CH row on spec 01).

### F9 (should fix): the code chunker's nesting bound is in the code, not the spec

- **Where.** Section 12, step 4 ("A larger definition is split by recursing into its children"); `codechunk.py` `MAX_NESTING = 32  # [CAL]`, with the parser's docstring: "down to `MAX_NESTING` definitions deep".
- **What is wrong.** Below 32 levels, a definition becomes a statement. This changes chunk boundaries for deeply nested code and bounds the recursion on a hostile file. It is a threshold missing from the spec (review checks 5 and 6).
- **Fix.** Add to step 4: "Definitions nested more than 32 `[CAL]` deep are statements of their enclosing definition (a bound on the recursion of a hostile file)." Since this is chunking logic, also state that a change to the bound raises the chunker version (ING-207).

### F10 (should fix): open point 13 leaves M1 key names to the implementer

- **Where.** Open point 13; section 8.3, **`native` keys per format**.
- **What is wrong.** The Email and Jupyter parsers are base formats of M1 (section 21). Spec 01 7.4 says spec 03 "names the `native` key that holds each part". An open point that leaves the names to whoever builds the parsers is a design decision handed to the engineer (review check 6). It has no real trade-off.
- **Fix.** Name them now, for example Email `part_index`; Jupyter `cell`, `cell_type`, `cell_lines` (`[start, end]`, 1-based within the cell). Then remove open point 13 (its number is not reused).

### F11 (should fix): the open points' heading does not fit three of them

- **Where.** "Open points", lead line: "To be verified when M1 is implemented:".
- **What is wrong.** Open point 12 is the design of M2's regex path rules. Open point 10 is a question for the owner (a hard memory bound on macOS). Open point 11 needs a choice between the answer cap and the code parser's answer form. None of the three is verified by implementing M1.
- **Fix.** Use the lead line "Unsettled:", and give each point its milestone or owner: 12 is M2 with spec 08's scope work (spec 16 section 11.2 holds the exit test); 10 is for the owner; 11 is M1.

## Minor

1. **Unmarked numbers.** Office work, "a step for every 64 characters" (`_CHARS_PER_STEP`): mark `[CAL]`. HTML hidden content: `em` and `rem` "at 16" is the browsers' default font size, an assumption, so mark it `[CAL]`; "96 pixels to the inch" is CSS's fixed ratio and could carry `[LIT]` (CSS Values and Units). The `text-indent` bound "-1,000 pixels" is the same constant as `left` and `top`: say "at or below the same bound".
2. **`[LIT]` with no citable source.** "HTML nesting and text nodes": `[LIT]` "the built-in limits of `libxml2` 2.14". Name the constants and where they are defined (`xmlParserMaxDepth` 256, the HTML parser's 255, `XML_MAX_TEXT_LENGTH` 10,000,000), or a research or supply-chain note. The locked `lxml` 6.2.1 bundles libxml2 2.14 (U17's audit tested 2.14.6).
3. **ING-105 and Excel.** The rule says "a base parser that reads its text with a third-party library has the version `<revision>+<library version>`". The Excel parser now reads every part itself with `lxml`, and `openpyxl` gives only single values, yet its version carries `openpyxl` and leaves `lxml` out. An `lxml` update changes Excel text with no `stale_processing`. The exception is stated, so this is not a contradiction. Either add `lxml` to the Excel version or give the reason for leaving it out. D-108 lists the parsers that use `lxml` and does not name Excel; the register entry could say so (licence-neutral).
4. **PowerPoint `show`.** "a slide whose `show` is present and not true (`0`, `false`, `off`)" reads as either "only these three" or "anything not true". The code hides a slide when the value, lower-cased, is not `1`, `true` or `on`. Write "present and not `1`, `true` or `on`, in any case", matching the shape rule.
5. **Measured figures inside a requirement.** "Office package" (about 187 to 227 pages, about 410 MiB) and **The parse memory limit** (1 to 21 MiB, 0.20 to 0.36 s, 0.4 to 1 GB) are measurements, not testable clauses, yet ING-103 says the limits "are part of this requirement". Mark them as notes ("Measured on one laptop, not a requirement: ...") so that no test is expected for them.
6. **Path rules, the `regex` skip.** "An entry with a `regex` field that a layer still holds when the metadata step runs is skipped". Since the load refuses that layer's whole list (CFG-110), say when this can happen: settings handed to the step without the registry, as `metadata.py`'s docstring says. Otherwise a reader looks for a path that does not exist.
7. **Declared-encoding list.** "ISO-8859-1 to -16" includes -12, which does not exist; `_DECLARABLE` leaves it out. Write "ISO-8859-1 to -11 and -13 to -16", here and in SEC-091.
8. **ING-144.** "starred whole" and "masked by itself" are shorthand. Say "every character replaced by `*`" and "scanned and masked on its own".
9. **8.3 HTML row.** The list of elements a viewer does not show as text omits `img`, `picture`, `map`, `area`, `hr` and `wbr`, which `_SKIPPED` drops ("media" covers only some of them). Add them, or say "and the other elements listed in the parser's skip set". The behaviour is the same; the list is incomplete.

## Pass-1 findings

| Finding | State at 6f59a61 |
|---|---|
| F1 Excel row | Resolved: 8.3 Excel row follows ING-147 and `office.py` |
| F2 Word rule | Resolved: rules (a) to (c), the conditional-format order, `w:tblLook`, numbering not read, the eight-row truth table; the table checks against the stated XOR rule; open point 9 holds the unverified defaults case |
| F3 regex limit 3 | Fallen away: regex rules leave M1 (CH-135) |
| F4 float form | Resolved for `1e16`, `10**16`, `0.00001`, `0.0001`, `9999999999999998.0` with the test's hashes; zero is new F2 |
| F5 EPUB causes | Resolved: `resource_limit`, `too_many_attributes` for the HTML parser only; start-tag row says EPUB and XML are not covered |
| F6 unexpandable value | Fallen away (no regex in M1) |
| F7 tracking | Settled by order (pass 2 after the fix batches); owner reporting is new F4 |
| F8 regex cost | Fallen away; open point 12 and spec 16 section 11.2 carry the M2 work |
| F9 PDF direction | Resolved by per-line reading frames and rule (4)'s choice for outline positions |
| F10 warning labels | Resolved: positional labels per format, from 0 |
| F11 parser versions | Resolved: PyYAML in Markdown's; `lxml` and `pypdf` named as left out; `safe_lxml.lxml_version` gives `unknown`; Excel noted in minor 3 |
| F12 file-time candidates | Resolved (ING-161) |
| F13 `ATTEMPTS` | Resolved: 200 `[CAL]` |
| F14 two-digit years, order, PDF zones | Resolved; the PDF grammar matches `_PDF_DATE_RE` (`+HH'` alone is not accepted, as written) |
| F15 manual tags | Resolved: the call's tags only, replaced by a later call's tags; root tags not kept; matches `metadata.py` `_tags` |
| F16 open point 7 | Resolved: removed, values in the table; no living file cites it |
| F17 threaded comments | Resolved: the requirement states the fixture, and `test_pptx_modern_threaded_comment_absent__ING_333` exists (the writer's item 5 is already met) |
| F18 native keys | Resolved except Email and Jupyter names (new F10) |
| F19 libxml2 marks, spans, `gridSpan` | Resolved; source of the `[LIT]` is minor 2 |
| F20 PowerPoint, Excel values | Resolved for shapes; slide wording is minor 4 |
| F21 ING-160 length | Resolved: **Reading a date** and **Extractor** below the table |
| Minors 1 to 10 | Resolved (CFG-123 citation dropped; formats named; `fnmatchcase`; 00:00 and before-12:00 edges; a property's list; `date_unparsed` includes file times; SEC-091 per parser in spec 15; ING-103 testable wording; `textarea` read; U17 items carried) |

## Decisions

| Decision | Check |
|---|---|
| D-006 | Syntax-aware chunking kept; files over `SYNTAX_MAX_BYTES` take the fallback, as the owner chose (U17-T2) |
| D-037, D-076 | Step order unchanged; tables on for the formats D-076 (c) names; Email and Jupyter tables are F8 |
| D-101, D-103, D-114 | Golden vectors match the test; `null` for an absent allow-list field (D-103); float form F2 |
| D-108 | `lxml` for HTML, EPUB, XML and the Office parts; the exit text unchanged; Excel not named in D-108 (minor 3) |
| Owner, 2026-12-21 (regex path rules leave M1) | Refused at write and load, skipped at extraction; section 21 and spec 16 section 11.2 agree |
| Owner, 2026-12-21 (no DTD in Office) | Stated in the Office prolog row and SEC-091 (overlap: F5) |
| Owner, 2026-12-19 (keyword's own column) | Stated, but with a keyword test that differs from spec 15 and the code (F1) |

## In place

"Last changed" reads `2026-12-22 (CH-141)`. There are no update notes or addenda. Open point 7
is removed and its number is not reused; the footer names 1 to 4 and 7. The new dated owner
citations are F3. No open point is already settled: 5, 6, 8, 9, 10 and 11 are open questions,
12 is M2 design, and 13 should be settled now (F10).

Not ready: 2 must-fix findings

## Audit

All findings confirmed.

| Finding | Outcome |
|---|---|
| F1 (must) | Spec 03's "Tables in the scan" points to spec 15 section 5.4, which owns the readings (with the specs 01/15/16 review F4). |
| F2 (must) | Fix the float sentence (Python writes `0.0`, `-0.0`); add zero and negative zero to the golden table. |
| F3 | Replace dated owner citations in the body with CH numbers. |
| F4 | Keep `approved`: the coordinator choices (U16-R6, S5, S7, U17-R5, S5, the per-line PDF frames) are within the approved scope; they are listed for the owner at check-in C3. |
| F5 | The Office prolog row points to SEC-091. |
| F6, F7, F9, F11 | Fix the text from the code (`generated` skip effect on an existing source and the `tmp/` copy; the exact CSV delimiter rule; `MAX_NESTING` 32; open-points heading). |
| F8 | Spec 03 states that Email and Jupyter set `has_tables`, so the table settings mark them stale; their parsers are built to it. |
| F10 | Name the Email and Jupyter `native` keys now; open point 13 closes. |
| Minor 1 to 9 | Fix the text. |

## Re-review of the fix round

Scope: `git diff cae77b1 18922f9 -- docs/specs docs/plans/2026-11-29-m1-phases.md` (commits `c093acc`, `5800bfe`, `18922f9`; CH-143 to CH-146, CH-148 to CH-154), against both audits and both writers' "Fix round" sections. Code: `ingest/tables.py`, `ingest/parsers/office.py` at `eed2728` (unchanged in `src/` since), `parsers/html.py` `_SKIPPED`, `parsers/csv.py` `_delimiter`, `codechunk.py` `MAX_NESTING`, `tests/ingest/test_fingerprint.py`, `tools/trace_check.py`.

| Command | Exit | Result |
|---|---|---|
| `uv run python tools/spec_check.py` | 0 | Defined: 1894; duplicates: none; undefined: 0. Ranges: 396; problems: 0 |
| `uv run pytest -q --suite docs --suite config --suite pipeline` | 0 | `2944 passed in 43.19s` |

| Severity | Count |
|---|---|
| must fix | 0 |
| should fix | 4 |
| minor | 8 |

### Audited findings: resolved as decided

| Finding | State |
|---|---|
| Spec 03 F1; specs 01/15/16 F4 | Resolved. **Tables in the scan** is one paragraph pointing to spec 15 5.4; its list of readings matches 5.4's five readings and the allow marker. Nothing spec 03 needed was lost: block-quote markers, the marker's removal before the keyword test, the leftmost-keyword fallback, the cost, the `*` rule and every place are all in 5.4 now (but see S4 for the restated masking rule) |
| Spec 03 F2 | Resolved. Section 4 writes zero positionally; the golden rows `0.0` and `-0.0` match `test_fingerprint.py` lines 141 and 142 |
| Spec 03 F3 | Resolved. No "owner, 2026-..." left in specs 01, 03, 15 or 16 |
| Spec 03 F5; specs 01/15/16 F10 | Resolved: SEC-091 keeps the parser options, and section 6.1 holds the scan with the three-row table the audit asked for (six rows). Spec 03's pointer text is S3 |
| Spec 03 F6, F7, F9, F10, F11 | Resolved. ING-022 and ING-245 state the `generated` effects; the CSV rule matches `_delimiter` (30 lines, fewer than two fields passed over, score (matching records, field count), tie to the earlier candidate, default `,`); step 4 states `MAX_NESTING` 32 `[CAL]` and the chunker version; Email and Jupyter keys named, open point 13 removed and listed as used; heading reworded (minor M8) |
| Spec 03 F8 | Resolved in the spec (9.1 `tables` row, 8.3 rows). `formats.py` has no `eml`, `msg` or `ipynb` entry yet; Task 21 builds them, as the writer's item 4 says |
| Spec 03 minors 1 to 9 | Resolved. The HTML row matches `_SKIPPED` exactly; minor 7 fell away with the list now in 6.1, which reads "n = 1 to 11 and 13 to 16" |
| Specs 01/15/16 F1, F2 (must) | Resolved. 6.1's name list and comparison rule match `_DECLARABLE` and `_NAME_SEPARATORS` (`[-_\s]`, upper-cased). Its encoding table matches `_SIGNATURES`: UTF-32 only by a first `<`, UTF-16 without a mark only by `<?`, a UTF-32 mark refused because the prolog then does not start with `<` |
| Specs 01/15/16 F9 (FB-S3) | Resolved. 6.1's first row ("UTF-8 byte order mark: must be on the list") matches `_check_prolog`'s `prolog.codec in (None, "utf-8")` at `eed2728` |
| Specs 01/15/16 F3 (must) | Resolved. SEC-063 and 5.4 "The allow marker" name readings 3 and 4 only, with reading 5's places still masked. This matches `_keyword_lines` and the header filter, and `_secrets` never checks the marker |
| Specs 01/15/16 F5, F6 | Resolved as decided: the exit test sits in ING-181 with `[CAL]` bounds and the U15 list by series; spec 16's map row and 11.2 point to it; phase map 5.2 has both M2 rows. Leftovers are S1, S2, M5 and M6 |
| Specs 01/15/16 F7 | Resolved. The fallback bullet matches `_spans`/`_rows`: every line is numbered (`enumerate` over all lines), blank lines get no unit but count, and a Markdown delimiter row is counted. The `tables`-off parenthetical has been added |
| Specs 01/15/16 F8 | Resolved by citation ("tested under ING-142"; "tested under SEC-060, SEC-063, SEC-071, SEC-072 and ING-094") |
| Specs 01/15/16 F11 | Resolved. The allowance counts only laid-out tables (`budget` sums `layout is not None`), both terms are `[CAL]`, and the grouping matches the loop (`not group and spent + cost <= budget`; group read at `max(head_size, _GROUP_ROWS)`). The cost sentence matches `_secrets` |
| Specs 01/15/16 F12, minors 1 to 8 | Resolved. "Laid out" is defined once; its rule that readings 4 and 5 drop a table whose grid has more row entries than twice its text plus 64 Ki matches `_placeable`, with reading 3 still using `layout`. The keyword test order (camel break, then lower-case, then split) matches `_header_keyword` |

### Should fix

**S1 (should fix). Spec 03 section 21 and open point 12 still say spec 16 holds the M2 exit test.**
- **Where.** Section 21, line 720: "(spec 16 marks these requirements `parts` and holds their exit test, section 11.2)". Open point 12: "spec 16 section 11.2 holds the exit test", "U15-R1 to U15-K2", and "the bounds on validating and matching it" listed as unsettled.
- **What is wrong.** After CH-145 and CH-154, spec 16 11.2 says the exit test is "the M2 exit test that ING-181 states". So spec 03 and spec 16 now point at each other. The audit of specs 01/15/16 F6 also asked for the same list by series in open point 12, and the ambiguous range "U15-R1 to U15-K2" is still there. ING-181 now gives `[CAL]` bounds, so "the bounds" are no longer wholly unsettled.
- **Fix.** Section 21: "(spec 16 marks these requirements `parts`; ING-181 holds their M2 exit test)". Open point 12: "M2, with spec 08's scope work; ING-181 holds the exit test. The syntax a rule may hold and how its `value` template is read (U15-F10), within ING-181's `[CAL]` bounds", and either the series list or "the cases ING-181 lists".

**S2 (should fix). ING-181's M2 exit test: a wall-clock refusal, and two bounds with no outcome.**
- **Where.** ING-181, "**M2 (exit test; CH-154).**"
- **What is wrong.**
  1. A rule is "refused with `CFG_VALUE_INVALID` unless ... it validates in at most 0.1 s". So whether a setting is valid depends on machine speed and load. The same layer can be accepted at write and become an invalid value at load on a busy machine, which then drops the layer's whole list under CFG-110.
  2. "All rules of one list share one per-path budget of 1 s" does not say what happens when the budget runs out: which rules are skipped, and whether they are counted as `scope_rule`.
  3. "Compiled rules ... stay under 64 MiB" does not say what happens at the cap: eviction, or a refusal.
- **Fix.** State validation as a structural or work bound ("validation does work linear in the pattern's length") and keep 0.1 s `[CAL]` as the test's bound over the listed cases, not as a refusal condition. Add: "a rule not reached within the per-path budget gives no hint and is counted as `scope_rule`". Add the cache's behaviour at 64 MiB (for example, least recently used rules are dropped and compiled again).

**S3 (should fix). Spec 03's Office prolog row cites a label that no longer exists.**
- **Where.** Section 8.1, "Office prolog": "as SEC-091 (**No DTD in Office files**) states".
- **What is wrong.** CH-146 removed that bold label from SEC-091. The scan is now spec 15 section 6.1, "The Office prolog scan (SEC-091)". A reader searching for the label finds nothing.
- **Fix.** "as spec 15 section 6.1 (SEC-091) states".

**S4 (should fix). Spec 15 5.4 says spec 03 "does not restate it", but ING-144 and Tables in the scan do.**
- **Where.** Spec 15 5.4, opening line and "Cells, caption and summary". Spec 03 ING-144, **Masking**, and **Tables in the scan**, last sentence.
- **What is wrong.** Both files state the grid, caption and summary mask and the `*` rule, and the wording has already drifted. Spec 03 says "every character replaced by `*`" and "scanned and masked on its own" (its minor 8). Spec 15 keeps the shorthand "starred whole" and "masked by itself" that minor 8 replaced. The two say the same thing today. That is the two-owner pattern F1 and F4 set out to end.
- **Fix.** Pick one owner. Either ING-144's **Masking** reads "The stored cell grid, the caption and the summary are masked as spec 15 section 5.4 (**Cells, caption and summary**) states", and Tables in the scan drops its `*` clause; or 5.4 drops "and does not restate it" and points to ING-144 for that paragraph. In either case, use the plain wording in spec 15.

### Minor

1. **6.1, the charge.** "A step for every 64 characters it reads": `_Prolog.more` charges `work.chars(len(chunk))` on the bytes read, plus one step per loop. For UTF-16 or UTF-32 that is more steps per character than the spec says. Write "for every 64 bytes it reads, and a step per construct". The 64 carries `[CAL]` in spec 03's Office work row but no mark in 6.1.
2. **6.1, the encoding table.** `FF FE 00 00` matches both the UTF-16 byte order mark row and the UTF-32 row. The outcome is the same (read as UTF-16 it gives U+0000, not `<`), but say "the first row that matches", or note that a UTF-32-LE mark reads as UTF-16 and gives U+0000.
3. **5.4 reading 4, a tie.** "The one that starts further left" leaves two keyed header cells starting at one column, in different header rows, undecided. The code takes the earlier one in the grid's cell order (`sorted((lo, n, ...))`). Add "or, starting together, the one in the upper row" if the grid orders cells by row.
4. **Spec 01 open point 3 against spec 03 8.3.** The open point asks whether an attachment's tables give the email "table ids (and `has_tables`)". Spec 03 already says `eml` and `msg` declare `has_tables` without condition. Drop "(and `has_tables`)", or note that the capability is settled and only the attachment blocks' table ids are open.
5. **ING-181 exit test wording.** "Refused with `CFG_VALUE_INVALID` ... when its layer is loaded": at load a value is invalid and handled as CFG-110 states, not refused with a code (the next paragraph, **Refused at write and at load**, says this correctly). Also, "refused or held within these bounds" does not decide U15-F10's expected outcome (is `value = 'C:\docs'` kept as written, or refused?). Open point 12 can carry that (S1).
6. **Tracing the M2 exit test.** The audit's reason ("so the M2 trace check asks for it") does not hold. `trace_check.py` selects IDs by the map's milestone (`milestone_ids`), and ING-181 is M1, so `--milestone M2` never lists it, exactly as for SEC-093. The test's real homes are phase map 5.2 and the M2 plan. No spec change is needed; the M2 kickoff should name it.
7. **CH-147 is unused.** `docs/changes.md` runs CH-146, then CH-148. That is harmless, but a later writer may take the gap for a lost row. Consider a note in the kickoff.
8. **Open points lead line.** "Each point names who settles it and by when", yet point 10 names no milestone. Point 9 reads "M1, checked in Word ... Not checked in Word.": drop the last sentence or say "Not yet checked".

### In place

The headers read `2026-12-22 (CH-143)` for spec 01, `(CH-144, CH-146)` for spec 15, `(CH-145)` for spec 16 and `(CH-154)` for spec 03, and each CH row is in `docs/changes.md`. The fix round added no dated notes, addenda or placeholders. Open point 13 is removed, its number is listed as used, and no living file cites it.

Ready for approval

## Audit of the re-review of the fix round

No must-fix. S1 to S4 confirmed and fixed directly by the coordinator (CH-155): pointers to spec 15 section 6.1 and to ING-181; open point 12 reduced to the design; ING-181's exit test no longer makes validity depend on a clock and states what happens past the budget and the cap; spec 15 5.4 wording and "masked whole"; the 64-byte charge marked `[CAL]`. Minor: the trace-check reason in the earlier audit was wrong (ING-181 is an M1 ID; the exit test is carried by phase map 5.2 and the M2 plan, as SEC-093's is), accepted as is; CH-147 stays unused. Specs 01, 03, 15 and 16 stay `approved`: the changes clarify inside approved decisions, after a spec review with no must-fix left; the owner is told at check-in C3.
