# Review: spec 03 rewrite, pass 1 (commit 9e2dec5, CH-118 to CH-129)

| | |
|---|---|
| File | `docs/specs/03-ingestion.md` as of 9e2dec5 (unchanged at HEAD 238186e) |
| Diff | `git show 9e2dec5 -- docs/specs/03-ingestion.md` |
| Sources checked | decision log (D-037, D-076, D-101, D-108, D-114); master spec (MST-093, MST-126, MST-202); spec 01 sections 3, 7.2, 7.4 (DAT-090, DAT-092); spec 12 (CFG-110, CFG-121, CFG-123); spec 15 (SEC-040, SEC-065, SEC-071, SEC-091, SEC-092); `docs/plans/reviews/m1-p2-u15.md` and `m1-p2-u16.md` with their audits; `docs/plans/reports/m1-p2-fb-u15.md`, `m1-p2-fb-u15b.md` (holds FB-U15c), `m1-p2-fb-u16a.md`, `m1-p2-fb-u16b.md`, `m1-p2-task-19.md`; `docs/specs/reviews/p2-ch111-115.md` |
| Code checked (committed, `git show HEAD:`) | `ingest/metadata.py`, `config/keys_ingest.py`, `config/registry.py`, `ingest/parsers/office.py`, `pdf.py`, `html.py`, `epub.py`, `safe_lxml.py`, `structured.py`, `csv.py`, `xml.py`, `markdown.py`, `rtf.py`, `code.py`, `ingest/parse_child.py`, `ingest/parse_pool.py`, `model/ids.py`; tests `tests/config/test_keys_ingest.py`, `tests/ingest/test_metadata.py` |
| Not run | No regex or parser probe was run (the brief allows only the listed checks). Findings marked "by reasoning" follow from reading `re._parser`'s and the code's behaviour |

## Checks

| Check | Exit | Result |
|---|---|---|
| `uv run python tools/spec_check.py` | 0 | clean |
| `uv run python tools/doc_check.py decisions` | 0 | clean |
| `uv run python tools/doc_check.py open-items` | 0 | lists open points; nothing flagged |
| `uv run python tools/trace_check.py --milestone M1 --report-only` | 0 | report only |
| `uv run pytest -q --suite docs --suite config --suite pipeline` | 1 | 2,400 passed, 10 failed. All 10 are in `tests/ingest/test_codechunk.py` and `tests/ingest/parsers/test_code.py`, which other agents' uncommitted work touches (`decode.py`, `test_code.py`, `test_codechunk.py` are modified in the tree). No test that parses spec tables failed |

## Summary

| Severity | Count |
|---|---|
| must fix | 6 |
| should fix | 15 |
| minor | 10 |

The pressed points: the path-rule limits are precise for limit 2 (one varying repeat) but
not for limit 3 (F3); ING-095's Word order is not testable as written (F2); the parse-limit
causes match the committed `CHILD_CAUSES` except the three FB-U16c adds, and the table wrongly
gives EPUB two HTML causes (F5); the native-keys table matches the parsers in the keys it lists
but leaves out several keys the parsers set (F18). Nothing contradicts D-076 or D-108 (see
"Decisions" at the end).

## Must fix

### F1 (must fix): 8.3 Excel row contradicts ING-147 and the code on cells outside named tables

- **Where.** Section 8.3, Excel row: "each named table, or the used range outside named tables, is a table".
- **What is wrong.** In the committed parser a sheet with named tables reads its cells outside them as one `paragraph` per row (`office.py` `_parse_xlsx`, the `elif named:` branch, `items.append((r, min(cols), "row", ...))`), not as a table. A sheet with no named table is one table over its used range. ING-147 says the same: "A spreadsheet sheet without a named table is one table covering its used range". The old row ("each named table, or the used range, is a table") was consistent; the new words add a table that does not exist. A test written from the row fails on the code.
- **Fix.** "Sheet name as heading. A sheet with named tables gives a table for each (clipped as **Parse limits** says), and its cells outside them one paragraph per row, the row's cells joined by a tab; a sheet with none is one table over its used range, clipped (ING-147). Cached values."

### F2 (must fix): ING-095's Word rule is not testable: a precedence list beside a toggle rule, and the toggle rule left to ECMA-376

- **Where.** ING-095, **Word** clause.
- **What is wrong.**
  1. The clause lists the levels in order ("the run's own properties, its character style, its paragraph style, ... the table style ..., then the document defaults"), which reads as "the first that states it decides" (the committed code's rule: `office.py` `_paragraph_text`, lines 520 to 528). It then says the style levels "combine as ECMA-376 section 17.7.3 states for a toggle property", which is XOR, not first-wins. The two readings give different answers for a character style and a paragraph style that both set `w:vanish` (first-wins: hidden; XOR: shown).
  2. The rule is left to the standard, and the project's own record reads it two ways: U16-R3's scenario says a character style's `w:val="0"` under a hidden paragraph style does not unhide the text; its audit says it shows the text. The writer's note in `p2-spec03-rewrite-1.md` records this.
  3. Decisions an engineer must make are absent: what the document defaults do (a base value the style toggles flip, or absolute); how a `basedOn` chain resolves inside one level (the nearest stated value, or XOR along the chain); in which order the `w:tblStylePr` conditional parts apply and which wins (whole table, bands, first and last row and column, corners); what applies when the table has no `w:tblLook`; whether numbering's run properties count.
  4. FB-U16c's uncommitted `office.py` docstring already decides each of these (the run's own value decides; else document defaults on means hidden; else the table, paragraph and character levels, each the first value its `basedOn` chain states, combine by XOR; conditional parts in the standard's order, a later one overriding; no `w:tblLook` takes only the whole-table part; numbering not read). The spec must carry the decision, not the code.
- **Fix.** Replace the Word clause with explicit rules and a small truth table, for example:
  > **Word:** a run whose effective `w:vanish` is on, found as follows (ECMA-376 Part 1, 17.7.3; CH-123). (a) The run's own `w:vanish`, when it states one, decides (`w:val="0"` keeps the run). (b) Else, when the document defaults (`w:docDefaults/w:rPrDefault/w:rPr`) set `w:vanish` on, the run is hidden. (c) Else three levels each give on or off: the table level (in a table), the paragraph style and the character style. A style level's value is the first `w:vanish` its `basedOn` chain states, off when none does. The table level is the table's style (with no `w:tblStyle`, the document's default table style) with the conditional parts (`w:tblStylePr`) that apply to the cell, in this order, a later one overriding an earlier: whole table, column bands, row bands, first row, last row, first column, last column, the four corner cells; each part other than the whole table applies only when the table's `w:tblLook` turns it on, and a table with no `w:tblLook` takes only the whole-table part. The run is hidden when an odd number of the three levels are on. Numbering's run properties are not read.
  >
  > | Character style | Paragraph style | Table level | Hidden |
  > |---|---|---|---|
  > | on | off | off | yes |
  > | on | on | off | no |
  > | `w:val="0"` | on | off | yes |
  > | on | on | on | yes |

  If the owner or coordinator wants another reading for (b), say so there; whichever it is, the spec states it.

### F3 (must fix): limit 3's description of what is "no group" contradicts the refused probes and the parser

- **Where.** **The regex limit**, item 3: "An alternation of single characters, or one whose branches share their first character and differ in one character after it, is read as a character class and is no group".
- **What is wrong.** The count is of `BRANCH` nodes after Python's `re` parser rewrites the alternation (`keys_ingest.py` `_alternation_ways`). The parser (by reasoning from `re._parser._parse_sub`, unchanged in 3.12 and 3.13) moves out any leading item all branches share, repeatedly, then makes a class only when every remaining branch is exactly one literal or one non-negated class. The spec's words disagree with that in both directions:
  - `(?:aa|a)`: the branches share their first character and "differ in one character after it" (`a` against nothing), so the spec calls it a class (1 way). The parser keeps a two-way branch (one branch is empty), and this is U15-R4's probe: `(?:aa|a)` three times is refused at 8 ways (`_OVER_THE_ALTERNATION_CAP` in `tests/config/test_keys_ingest.py`). A test written from the spec's words would accept it.
  - `(?:a|[0-9])` and `(?:a|\d)`: not "single characters", so a group by the spec (2 ways); the parser makes a class (1 way).
  - `(?:a|[^b])` and `(?:a|.)`: unclear in the spec; the parser keeps a two-way branch.
  - `(?:abc|abd)`: shares two characters; the spec's "first character" wording only loosely covers it; the parser makes `ab[cd]`.

  The owner asked for the limits stated precisely enough to test; limit 2 is, limit 3 is not.
- **Fix.** Replace the sentence with:
  > An alternation group counts its branches as Python's `re` parser leaves them: the parser first moves out of the group any leading character (or class, or `.`) that every branch starts with, again and again, and then, when every remaining branch is exactly one character or one class that is not negated (`[...]`, `\d`, `\w`, `\s`), turns the group into a class, which counts 1. So `(?:a|b)`, `(?:ab|ac)`, `(?:abc|abd)` and `(?:a|[0-9])` count 1; `(?:aa|a)` and `(?:ab|ab)` (a branch left empty), `(?:a|[^b])`, `(?:a|.)` and `(?:docs|data)` count 2. A conditional `(?(1)a|b)` is not counted.

  Add `(?:a|[0-9])` (accepted, 1 way) and `(?:a|[^b])` three times (refused, 8 ways) to the test lists so the wording is pinned.

### F4 (must fix): section 4's float form is still ambiguous for values a user can configure

- **Where.** Section 4, **Processing fingerprint**: "a float key as a JSON number in the shortest form that reads back as the same float, with `.0` for a whole value ... (every float key of the table has a default below 1e16, where that form is unambiguous, and a test holds each default below it; CH-121)".
- **What is wrong.** U15-F14's case is a configured value, not a default: `ingest.pdf.heading_size_ratio`, `ingest.secrets.entropy.base64_min` and `.hex_min` have a minimum and no maximum, so `1e16` is a valid setting, and CH-121 pins defaults only. Two more readings split at the low end: `canonical_json` writes floats with Python's `repr` (`json.dumps`; `model/ids.py`), so `0.00001` is `1e-05`, while "the shortest form that reads back" is `1e-5`. `ingest.ocr.min_confidence` (0 to 1) and the entropy keys accept such a value. D-114's encoding cannot change after the first release, so the bytes must be fixed for every value the registry accepts, not only for defaults.
- **Fix.** State the form exactly, as the code writes it: "a float key as Python's `repr` of the float writes it (what `json.dumps` gives): the shortest decimal that reads back as the same float, with `.0` for a whole value below 1e16 (`1.0`, `1.15`), and exponent form with a two-digit exponent at least, `e+16` or `e-05`, from 1e16 up and below 1e-4 (`1e+16`, `1e-05`)". Add golden byte checks for `1e16` and `0.00001` to the golden-vector test. (Alternatively give each float key a registry maximum below 1e16 and a minimum of 1e-4 or 0, but the exact form is simpler and covers every value.)

### F5 (must fix): the "Parser causes" table gives EPUB two causes it never raises

- **Where.** **Failure detail across the child**, "Parser causes" table, row `resource_limit`, `too_many_attributes`: "HTML parser, and EPUB through it"; and **Parse limits**, "HTML attributes" row.
- **What is wrong.** The EPUB parser reads every spine item with `safe_lxml.parse_xml` (`epub.py` line 231) and hands the tree to `html.read_page`; it never calls `safe_lxml.parse_html`, which holds both the attribute pre-scan and the `ERR_RESOURCE_LIMIT` check. So EPUB items fail libxml2's limits as `malformed_xml` (as the "HTML nesting" row itself says), and no attribute limit applies to them. The causes table and the **Parse limits** text disagree with each other and with the code, and a test that an EPUB with a 1,001-attribute tag fails with `too_many_attributes` would fail.
- **Fix.** Causes row: "`resource_limit`, `too_many_attributes` | HTML parser". **Parse limits**, "HTML attributes" row: add "The check applies to the HTML parser only; EPUB items and XML files are parsed as XML, whose attribute handling this limit does not cover" and, if a bound for them is wanted (U17-F8 adds a start-tag size backstop for HTML), put the question in Open points.

### F6 (must fix): a scope rule whose `value` cannot be expanded is counted only when its regex matches

- **Where.** **Skipped at extraction**: "A scope rule with ... a `value` its `regex` cannot expand (a capture the regex lacks, an escape `re` does not accept, such as `C:\docs`) gives no hint. ... Each such rule is counted once per document".
- **What is wrong.** `metadata.py` `_path_rule` calls `match.expand(template)` only after `re.search` finds a match; a rule whose regex does not match the path returns `(None, None)` uncounted, whatever its template. So a rule `regex = 'nomatch'`, `value = '\g<x>'` is never counted, while the spec says it is counted for every document. The first three conditions (no `key`, no `value`, neither `glob` nor `regex`) are counted for every document, as the spec says.
- **Fix.** Say what the code does: "A scope rule with no `key` or an empty one, no `value`, or neither `glob` nor `regex` gives no hint and is counted for every document. A rule whose `value` its `regex` cannot expand (...) gives no hint and is counted for each document whose path the rule matches." Or change the code to check the template once (`re.compile(regex)` and a trial `expand` against the regex's groups) and count it for every document; either way, one test pins the case of a regex that does not match.

## Should fix

### F7 (should fix): the spec states behaviour the committed code does not have yet; status and tracking

- **Where.** CH-123 to CH-126 text.
- **What is wrong.** Several statements describe FB-U16c (in flight, uncommitted) rather than the committed code, while the CH rows cite FB-U16a and FB-U16b as sources. That is allowed (spec before code), but each needs its exit test tracked, and two carry choices not yet put to the owner.

  | Spec statement | Committed code | Tracked in |
  |---|---|---|
  | ING-095 Word toggle combination, `w:tblStylePr` | first level that states `w:vanish` decides; table style's own `w:rPr` only | FB-U16c (U16-R3) |
  | Parse limits "One table": Office drops an oversized table with a warning | `_refuse_large` raises `table_too_large` and fails the document | FB-U16c (U16-R6, coordinator's choice, owner told at C3) |
  | Parse limits "One Office document": `document_too_large`; sheet and table parts read once | absent | FB-U16c (U16-R1) |
  | `CHILD_CAUSES` holds `resource_limit`, `too_many_attributes`, `document_too_large`; a scan test | absent (`parse_child.py` at HEAD); `tests/ingest/test_child_causes.py` untracked | FB-U16c (U16-R5, U17-F13) |
  | ING-114 (0): reading direction from the characters' baselines | frame from `/Rotate` alone (`pdf.py` `_frame`) | FB-U16c (U16-R2) per the kickoff |

- **Fix.** No text change needed for the first four beyond F2. Record in the kickoff that pass 2 checks each row against FB-U16c's tests. Per `.claude/rules/specs.md`, the file may stay `approved` only if U16-R6's drop-and-warn and U15-R4's cap of 4 are treated as clarifications inside decisions already taken; tell the owner at C3, as the U16 audit says.

### F8 (should fix): the regex cost claim is not verifiable, and backreferences break it (by reasoning)

- **Where.** **The regex limit**, the paragraph after the list: "With one varying repeat and at most 4 ways, matching a path costs time at most linear in the path length times that repeat's span times the ways".
- **What is wrong.** (a) No test can verify the bound for every regex; FB-U15b's report itself calls it "a sufficient condition, not a measured one". (b) It does not hold for a backreference, which the check accepts (`(?P<p>[^/]+)/(?P=p)/` is in `_AT_MOST_ONE_VARYING`). For `(.+)\1x` (one varying repeat, no alternation, accepted by all three limits), a search over a run of `a` tries each start, each length `L` of the group, and compares `L` characters for `\1`: about n^3/24 character comparisons, near 3 x 10^9 at 4,096 characters, so seconds per path, against the timing test's 1 s bound. Not run here; the coordinator should probe it before C3, since it bears on the owner's invariant ("no pattern an agent can write stalls the worker").
- **Fix.** Reword to what is measured: "These limits keep the worst cases the timing test lists, searched over a 4,096-character path, within 1 s each (measured 0.17 to 0.26 s; CH-118)." And either refuse a backreference in a path-rule regex (a fourth limit, with its `detail.expected` row) or count it as a varying repeat; add `(.+)\1x` to the refused list if so.

### F9 (should fix): ING-114 (0) does not say how a page's one reading direction is chosen, or what happens to text in another direction

- **Where.** ING-114 (0): "the page's reading direction comes from its characters' baselines".
- **What is wrong.** A page holding text in two directions (a landscape table drawn turned on an upright page, U16-R2's second case; a vertical margin label) needs a rule for which direction wins (most characters? first character?) and a statement of what the other text becomes (its lines break into single characters under the page's frame). An engineer would have to decide both.
- **Fix.** "The page's reading direction is the baseline direction (0, 90, 180 or 270 degrees in the displayed frame, each character's angle rounded to the nearest) that carries the most characters, the first in that order on a tie. Text in another direction is read in the page's frame and may break into short lines (ING-330)." Add the second sentence's case to ING-330.

### F10 (should fix): the `table_too_large=<...>` warning is not defined per format

- **Where.** **Parse limits**, "One table".
- **What is wrong.** "`table_too_large=<sheet name or table index>`" leaves open: PowerPoint (a slide and shape, not a sheet or a body index), the base of the Word index (`native.table` is 0-based, `table_id` is 1-based), a sheet with several named tables (which one), whether there is one warning per table or one with a count ("counts it": where?). A sheet name is document text, and ING-296 keeps document text out of log lines; the warning reaches the run report.
- **Fix.** "An Office parser drops it and adds one warning per dropped table: Word `table_too_large=table:<n>` (`n` its `native.table`), PowerPoint `table_too_large=slide:<s>/shape:<id>`, Excel `table_too_large=sheet:<i>` (`i` the 1-based sheet position) or `...:<i>/table:<j>` for a named table. The run report counts them." Using positions keeps document text out of the warning.

### F11 (should fix): ING-105's version rule disagrees with three parsers and leaves libraries out

- **Where.** ING-105: "the installed version of the library, read from the package metadata (`unknown` when it cannot be read)".
- **What is wrong.** The HTML, EPUB and XML parsers call `importlib.metadata.version('lxml')` with no fallback (`html.py` line 674, `epub.py` line 256, `xml.py` line 223), so a missing record raises instead of giving `unknown`. Separately, output also depends on libraries the version leaves out: the Office parsers read the core part, table parts and Word XML with `lxml`; the PDF parser's XMP fields come from `pypdf`; the Markdown parser's front matter from PyYAML (U17-F15). An update of those changes stored output with no `stale_processing`.
- **Fix.** Either give the three parsers the `unknown` fallback, or drop "(`unknown` when it cannot be read)" for `lxml` (a base dependency). Add one sentence: "Libraries a parser uses only for metadata or packaging (`lxml` in the Office parsers, `pypdf` for XMP) are not in its version" or put them in, as open point 8 does for the code parser.

### F12 (should fix): ING-161's "told apart by `extractor`" is false for file-time candidates

- **Where.** ING-161, last sentence; ING-160 **Extractor**.
- **What is wrong.** `fs_mtime` and `fs_birth` carry `metadata@1` under every parser version, so a re-extraction cannot add them as new rows told apart by `extractor` (DAT-092). The U15 re-review records that Task 27 keeps one file-time row. The spec does not say so.
- **Fix.** Add to ING-161: "File-time candidates (`fs_mtime`, `fs_birth`) are recorded once per version and not added again at re-extraction, since their extractor does not change."

### F13 (should fix): `ATTEMPTS` bounds which body dates are found and is not in the spec

- **Where.** ING-160.
- **What is wrong.** `metadata.py` parses at most `ATTEMPTS = 200` body matches per document, the most likely first; matches beyond that are never candidates. This changes output and is an unmarked threshold.
- **Fix.** Add to ING-160: "At most 200 `[CAL]` body matches are parsed per document, highest confidence first, then earliest; the rest give no candidate."

### F14 (should fix): ING-160's reading rules leave three choices to the code

- **Where.** ING-160, **Reading a date**.
- **What is wrong.**
  1. Two-digit years: "read as the latest such year not after the ingestion time" does not say whether "not after" compares the year or the date (ingested 2026-12-16, `12/31/26`: 2026-12-31 or 1926-12-31?). The code uses `dateparser`'s `PREFER_DATES_FROM = 'past'`; its result at that edge is untested.
  2. Day-month order: `12/03/21` gives `2021-12-03` in the code's test (month first, `dateparser`'s English default); the spec never says which order a numeric date takes.
  3. PDF zones: the spec lists `Z`, `Z00'00'`, `Z00'00`, `Z00'`, `Z00`, `Z'`, `+HH'mm'`, `-HH'mm'`. `_PDF_DATE_RE` also accepts `Z0000`, `Z0000'`, `+HH`, `+HH'`, `+HHmm`, `+HH'mm`, and a lowercase `d:` and `z`.
- **Fix.** (1) "a two-digit year is the latest year ending in those digits that is not later than the ingestion year"; add a test at that edge. (2) "A numeric date is read month first when the document's language is English (and when no language is detected), else in the order `dateparser` gives that language". (3) Write the grammar as the code has it: "`D:` (any case), `YYYY`, then optional `MM`, `DD`, `HH`, `mm`, `SS`; a zone `Z` optionally followed by `00`, `00'`, `0000`, `00'00` or `00'00'` or by `'`, or `+` or `-` then `HH`, an optional `'`, optional `mm` and an optional `'`".

### F15 (should fix): ING-183 does not say how a manual tag is ever removed

- **Where.** ING-183, last sentence.
- **What is wrong.** Manual tags are call and root tags; they are stored and "given back as the call's tags at the next version". So a root tag that the user removes from the root's `tags` is still given back at every later version and never leaves the source. The spec also does not say whether a later `ingest` call's tags replace the stored manual tags or are merged with them (`MetadataContext.call_tags` is "the `ingest` call's tags, or the source's manual tags": replace).
- **Fix.** Decide and state: for example, "At the next version the stored manual tags are given back as the call's tags unless the version comes from an `ingest` call with tags, whose tags replace them. Root tags are read from the root each time and are not stored as manual tags." If that is a design choice for the owner, put it in Open points.

### F16 (should fix): open point 7 carries a transient process note

- **Where.** Open point 7: "The budgets are being set in fix batch FB-U16c, near the parse answer's cap; their numbers go into the table once that batch lands."
- **What is wrong.** Living documents say what is true now; naming an in-flight fix batch and what will happen "once that batch lands" is history to be. U17's audit (F2) also answers its second half for HTML and EPUB (per-document budgets, as for Office).
- **Fix.** "7. The values of the per-document budgets on table positions and extracted characters (**Parse limits**), for the Office parsers and, from U17-F2, the HTML and EPUB parsers." The kickoff tracks FB-U16c.

### F17 (should fix): ING-333 exempts one statement from test

- **Where.** ING-333: "PowerPoint's modern threaded comments are other parts too and are not read; no fixture holds one."
- **What is wrong.** A requirement whose text says it has no test cannot be closed under rule 3 (every requirement it covers has a passing test).
- **Fix.** Either "a fixture holding a threaded comment (`ppt/comments/modernComment_*.xml`) shows its text absent" or move the sentence to section 17's known limits as unverified with an Open point naming the milestone that adds the fixture.

### F18 (should fix): the native-keys table leaves out keys the parsers set

- **Where.** Section 8.3, **`native` keys per format**.
- **What is wrong.**
  - Excel: rows outside named tables are `paragraph` blocks with `sheet` and `cell_range` (the row's range); the table says `cell_range` is "the table's range".
  - Tables off (ING-131): `_Builder.table` gives each row paragraph the table's native, so a Word row paragraph carries `table` and an Excel one `sheet` and `cell_range`; the table says `table` is "on a table block".
  - Word: `caption` blocks also carry `paragraph`; the table lists "paragraph, heading and list blocks".
  - ING-152's `ocr` and `ocr_confidence` keys are not listed.
  - `columns` is spec 01's "column names", not a key this spec adds.
  - Email and Jupyter: no key names for "part index", "cell index and type", "line range in cell"; no open point says when they are named.
- **Fix.** Add the cases above; list `ocr`, `ocr_confidence` (PDF and image, with the OCR extra); move `columns` out of the "adds" list; add "Email and Jupyter keys are named when their parsers are built (milestone ...)" to Open points or the row.

### F19 (should fix): parse-limit numbers without a mark, and limits the code has that the table lacks

- **Where.** **Parse limits**, "HTML nesting and text nodes" and "Stated ranges".
- **What is wrong.** "nesting past 255 levels, a text node over 10 MB" are libxml2 constants given without `[LIT]` and a source; `safe_lxml.py` says 256 levels for XML and 255 for HTML, while the row says XML items "fail at the same limits". The HTML parser clips `colspan` to 1,000 and `rowspan` to 65,534 (`html.py` `_MAX_COLSPAN`, `_MAX_ROWSPAN`), which the table does not state. A Word table with no `w:tblGrid` has no column count to clip `w:gridSpan` to; the code falls back to the cell limit, which the row does not say.
- **Fix.** Mark the libxml2 values `[LIT]` (libxml2's `xmlParserMaxDepth` and `XML_MAX_TEXT_LENGTH`, with the version or doc link) and give XML and HTML their own depths if they differ. Add a row: "HTML spans: `colspan` above 1,000 and `rowspan` above 65,534 are read as those values `[LIT]` (HTML standard, table processing model)." Add to "Stated ranges": "With no `w:tblGrid`, a `w:gridSpan` is held only by the one-table limit."

### F20 (should fix): ING-095's PowerPoint and Excel attribute values are narrower than the code

- **Where.** ING-095, **PowerPoint** and **Excel**.
- **What is wrong.** "a shape with `hidden` on its `p:cNvPr`" does not give the value; "a slide with `show="0"`" misses `false` and `off`, which the code reads as hidden (`(show or "1").lower() not in _ON`).
- **Fix.** "a shape whose `p:cNvPr` has `hidden` set true (`1`, `true` or `on`)", "a slide whose `show` is false (`0`, `false` or `off`)".

### F21 (should fix): ING-160 is one cell of eleven sentences

- **Where.** ING-160.
- **What is wrong.** The **Reading a date** and **Extractor** parts make the cell hard to read and to trace (the path rules were moved out of ING-181 for the same reason).
- **Fix.** Keep ING-160's first three sentences in the cell, ending "Dates are read as **Reading a date** below says". Move **Reading a date** below the table as a short list (relative expressions; the year rule; the three precisions with their examples; PDF dates; the scan limit; the `date_unparsed` count) and **Extractor** as its own line.

## Minor

1. **Refused at write and at load**: "never echoing the value (CFG-123)". CFG-123 is the secret scan of written values; the fixed message comes from the error catalogue. Cite CFG-121 (or drop the citation).
2. ING-170 uses "structured data" for `json`, `yaml`, `xml`, `csv` (the line source) and for `json`, `yaml`, `xml` (the unusable-title list, where `.csv` is a document extension). Name the formats in the second place instead of reusing the term.
3. Path rules, `glob`: the code uses `fnmatch.fnmatchcase`, so `?`, `[seq]` and `[!seq]` also work and `**` is two `*`. Say "matched as Python's `fnmatch.fnmatchcase` matches (`*` also matching `/`)".
4. ING-161: "up to 12 hours into the next" does not say whether exactly 12:00 UTC of the next day is a default (the code: not, `(w - 12 h).date()`); say "before 12:00 UTC of the next day". Also state that a date-only value is compared from 00:00 UTC of its day.
5. ING-183: "items of a list that are not text are ignored" applies to properties only (a rule's non-text list item is refused at write). Say "items of a property's list that are not text are ignored".
6. ING-160: `date_unparsed` also counts a file time out of range (`metadata.py`, `_fs_moment` failures); the spec names only a parser's text.
7. Section 8.3 HTML row and SEC-091: SEC-091 names `resolve_entities=False` for HTML too, which `lxml`'s `HTMLParser` does not take. Spec 03 explains it; spec 15's SEC-091 should say the same in its own words (dependent-file check, CH row).
8. ING-103: "never hangs the child" is not testable as worded; "fails that document within `ingest.limits.parse_timeout_s`, and within the **Parse limits** for the cases listed there" is.
9. HTML row "form controls": the code drops `select`, `datalist`, `button`, `input`, `option`, `optgroup`, not `textarea`. List them, or add `textarea` to the code.
10. Pass 2, from U17's audit (not this commit's scope, recorded so it is not lost): U17-F12 (owner, option A) extends ING-095 to `aria-hidden`, `font-size:0`, `opacity:0`, off-screen positioning, a hidden `<body>` or `<html>` (U17-F11) and RTF `\v`; U17-F2 gives HTML and EPUB a document budget; U17-F15 adds PyYAML to the Markdown parser's version (ING-105); U17-F7 gives EPUB `has_tables`.

## Decisions

| Decision | Check |
|---|---|
| D-037, D-076 | No change touches the step order. D-076(c) "table extraction on for ... EPUB": the spec keeps EPUB tables (8.3, 9.1); `formats.py` lacking `has_tables` for `epub` is a code gap (U17-F7), not a spec contradiction |
| D-101, D-114 | The float sentence (CH-121) leaves the bytes ambiguous for configured values (F4) |
| D-108 | The HTML and EPUB rows now name `lxml` only; the exit text (HTML through `beautifulsoup4` with the standard-library parser) is unchanged. No contradiction. The Excel parser now also parses with `lxml` (table and core parts), which D-108's parser list does not name; harmless for the licence, worth one word in the register entry |
| Owner, 2026-12-18 (U15-R1) | Limit 2 states "at most one repeat whose count can vary", with `?` counted and `{n}` not, as the owner chose, and is testable as written |
| Owner, 2026-12-17 (U16-F10, option A) | ING-095 drops and counts hidden shapes, hidden slides and `veryHidden` sheets and reads ordinary hidden sheets, rows and columns, as decided |

## In place

"Last changed" reads `2026-12-18 (CH-129)`. No dated history in the body. Open points 1 to 4
are removed and not reused. Open point 7 carries a transient note (F16).

Not ready: 6 must-fix findings

## Audit

All findings hold on the evidence given, except where noted. Every spec wording fix goes to the second spec pass, which runs after FB-U16c, FB-U17 and FB-U18 so that the text states the code as committed.

| Finding | Decision |
|---|---|
| F1 | Pass 2: the Excel row follows ING-147 and the code. |
| F2 | Pass 2: ING-095's Word rule written from FB-U16c's committed code and tests, with the truth table; the re-review of FB-U16c checks the code against it. |
| F3 | Pass 2: limit 3 described as Python's `re` parser counts ways, with `(?:aa\|a)` and `(?:a\|[0-9])` as examples. |
| F4 | Pass 2: the float form is the one Python's `repr` writes; golden byte checks for `1e16` and `0.00001` come with it (a small code follow-up if the test is missing). |
| F5 | Pass 2: EPUB's causes are those of `parse_xml`; FB-U17's HTML and EPUB budgets may add `document_too_large`, written as committed. |
| F6 | Pass 2: the spec follows the code: an unexpandable `value` is counted when its regex matches a path, the only time it is expanded. |
| F7 | Settled by order: pass 2 runs after the fix batches land. U16-R6 is reported to the owner at C3. |
| F8 | Holds and confirmed by probe: `(.+)\1x` passes all three limits and takes 1.6 s on a 4,096-character path. Third gap in this mechanism, so it went to the owner: owner, 2026-12-18, allow-list syntax (backreferences, lookarounds and conditionals refused; the existing limits bound the rest; a test of the worst accepted forms). Code in FB-U15d; spec text in pass 2, the cost sentence replaced by the allow-list and its test. |
| F9, F10, F12, F13, F14, F16, F17, F18, F19, F20, F21 | Pass 2, with the reviewer's wording as the starting point. F14 (1) also gets a test at the year edge in FB-U15d. |
| F11 | Pass 2 states the rule: libraries a parser uses for its text are in its version; `lxml` in the Office parsers and `pypdf` for XMP are named as left out. The `unknown` fallback for `lxml` in the HTML, EPUB and XML parsers goes to FB-U17. |
| F15 | Coordinator: root tags are read from the root each time and are not stored as manual tags; an `ingest` call's tags replace the stored manual tags. Code checked and fixed in FB-U15d; spec text in pass 2. |
| Minor | Pass 2. |
