# M1 P2 FB-U17b: second fix round on review unit U17

| | |
|---|---|
| Batch | FB-U17b of `docs/plans/2026-12-10-m1-p2-ingestion.md` (Tasks 19 and 20), from `docs/plans/reviews/m1-p2-u17.md`, sections "Re-review of FB-U17" and "Audit of the re-review of FB-U17" |
| Scope | U17-R1 to U17-R9, as the audit decides |
| Result | R1 to R9 fixed, with tests passing; 13 new tests and 2 changed tests. Nothing committed. R1 was parked for a while at the coordinator's request (FB-U16d's ownership of `parse_child.py`). The coordinator then confirmed FB-U16d does not edit `parse_child.py` or `test_parse_pool.py`, and R1 was applied again. Both files had stayed at HEAD content meanwhile, so the applied file is byte-identical to the one the planted faults ran on |
| New findings | N1 (an attribute-bomb bypass in the pre-scan at HEAD, fixed under R3), N2 (a Markdown front matter crash, not fixed); see "New findings" |

## Items from the audit and how each was met

| Item | What changed | Tests |
|---|---|---|
| U17-R1 answer bound in the child | `parse_child._encode_answer` encodes the answer with `json.JSONEncoder(ensure_ascii=False, allow_nan=False).iterencode` into a `BytesIO`, counts the UTF-8 bytes of each piece and raises `RagError` `ING_PARSE_FAILED`/`answer_too_large` as soon as the count passes `ANSWER_LIMIT_BYTES`. `_answer`'s success path uses it. `answer_too_large` is added to `CHILD_CAUSES`, so the cause crosses and `parse_pool._decode_answer` accepts it. `tests/ingest/test_child_causes.py` (FB-U16d's file, not edited) passes with it: the scan checks only that parser causes are on the list, not the reverse, so it needs no change. `ANSWER_LIMIT_BYTES` (64 MiB) is defined in `parse_child`: it cannot be imported from `parse_pool`, because `parse_pool` imports `parse_child` at module level (the import cycle the dispatch anticipated). One pool test changed (below) | `tests/ingest/test_parse_child.py`: `test_child_answer_past_the_limit_fails_before_it_is_built__ING_103` (the reviewer's 132 KB page with the bound lowered to 4 MiB: `answer_too_large`, traced peak 14 MiB, under 32 MiB, where HEAD reaches 433 MB; the parent decodes it as `answer_too_large`); `test_child_answer_bound_is_the_pools_and_holds_memory_at_it__ING_103` (the real 64 MiB bound equals the pool's; the page fails with a traced peak of 77 MiB, under 128 MiB); `test_child_answer_at_the_limit_is_sent_and_one_byte_over_fails__ING_103` (an answer of exactly the bound is sent, byte-identical to a one-shot encoding; one byte under the size fails; the text holds multi-byte characters, so a character count fails the test). Changed: `tests/ingest/test_parse_pool.py::test_answer_size_bound__ING_103`, whose first stanza now expects the child's short failure answer to be decoded (`len(decoded) == 1 and decoded[0] < 1024`), not `decoded == []` |
| U17-R2 CSS comments | `html._without_comments`: a linear `find` scan. A comment runs from `/*` to the next `*/`, or to the end of the value when none follows, as CSS reads it. The backtracking regular expression is gone | `test_html_unterminated_css_comment_is_linear__ING_103__ING_095`: a 210 KB `style` of `/* ` (about 26 s at HEAD) parses in under 2 s with its paragraph kept; seven comment cases, among them "an open comment hides the rest" |
| U17-R3 raw-text bodies in the pre-scan | `safe_lxml.check_start_tags` replaces the single expression `_WITHIN_LIMITS`. A possessive expression reads text, comments, doctypes and bogus comments, end tags (with their attributes, not counted) and start tags within the limits. It stops at a start tag over a limit (refused) or at a raw-text start tag. A loop then skips that element's body as libxml2 2.14 does. `script`, `style`, `xmp`, `iframe`, `noembed`, `noframes`, `textarea` and `title` run to `</name` in any ASCII case plus a delimiter; `script` follows HTML5's escape and double-escape states; `plaintext` runs to the end; a tag closed by `/>` has no body (libxml2 checked). Names compare in ASCII only, because `re.IGNORECASE` would match `ſ` for `s`. See N1: skipping raw text safely meant following comments and quotes too | `test_html_prescan_skips_raw_text_bodies__ING_103` (the reviewer's script probe and style probe are read; a bomb inside each raw-text body under four closing forms is read; a bomb after each body, after `<name/>` and `<name a='1'/>` (plaintext included), and after `</Script\n>` and `</style a='<b'>` is refused with no `lxml` call). Every expectation is first checked against libxml2 itself (`_libxml2_reads_a_bomb`) |
| U17-R4 front matter date text | `markdown._source_texts` records the last value node of each key whatever its style. It gives a text only when that node is plain, sliced from the start of the scalar's own `ScalarToken` (from `yaml.scan`, matched by end index), so a leading anchor or tag is left out. An alias resolves to its named node | `test_front_matter_date_raw_text_leaves_out_anchor_and_tag__ING_160__DAT_003`: `&d`, `!!timestamp`, both orders, an alias, an anchor on its own line, and a repeated key whose later value is quoted or tagged (U17-R6 R-e) |
| U17-R5 off-screen rule | `html._style_hides`: `position` `absolute` or `fixed` with a last `left` or `top` at or below -1,000 CSS px, or any `text-indent` at or below it (same units). A negative `bottom` or `right`, and any offset on a `relative` box, are read | `test_html_offscreen_is_left_or_top_of_an_absolute_or_fixed_box__ING_095` (26 styles, both sides); `test_html_extra_hiding_routes_dropped_and_counted__ING_095` changed: the `relative; right:-2000px` box is now read (`KEEP-REL-RIGHT`) |
| U17-R6 surviving faults | One case for each, recorded in the planted-fault table: R-a, R-b, R-c (now "a fixed box at `bottom:-5000px` is **read**", per R5), R-d in the R5 test; R-e in the R4 test; R-i and R-m in two new tests | `test_html_skipped_and_region_elements_standing_in_a_table_are_not_read__ING_110`, `test_html_table_budget_counts_the_escapes_of_its_cells__ING_103` (these two pass on HEAD by design: their red is the planted fault) |
| U17-R7 positions with tables off | `html._table` charges each cell's `width x height` positions whether tables are on or off, and its characters only when on | `test_html_table_positions_count_with_tables_off__ING_103` (ten 1000 x 1000 spanned tables fail `document_too_large` with tables off and on; four are read as paragraphs) |
| U17-R8 RTF `\binN` | `rtf._drop_hidden` walks with `_TOKEN.match` and copies the N characters after `\binN` to the output unchanged, never as groups or text, in hidden and visible text (as `_balanced` does) | `test_rtf_bin_data_is_skipped_in_hidden_and_visible_text__ING_095` (the probe; a visible `\pict\bin1 {` before a hidden run; a data brace inside hidden text) |
| U17-R9 docstring | The `html.py` docstring now says the tree is read directly, with no wrapper library (CH-128). The spec 03 section 8.3 `template` row is left for spec pass 2, as the audit says | none (text) |

## Parser revisions (ING-105)

| Parser | Revision | Why |
|---|---|---|
| `html` | 2 to 3 | R2 (an open comment hides the rest), R5 (the off-screen rule), R3 (pages read that were refused before), R7 (refusals) |
| `epub` | 2.1 to 3.1 | follows `html.PARSER_REVISION` (`epub.py` builds on it); R5 and R7 apply to its pages |
| `markdown` | 2 to 3 | R4 |
| `rtf` | 2 to 3 | R8 |

`safe_lxml` has no revision of its own: only `html` uses `parse_html`, while EPUB and XML go through `parse_xml`.

## Files changed

- `src/retrellysrag/ingest/parsers/`: `html.py`, `safe_lxml.py`, `markdown.py`, `rtf.py`.
- `src/retrellysrag/ingest/parse_child.py`.
- Tests: `tests/ingest/parsers/test_html.py`, `test_markdown.py` and `test_rtf.py`; `tests/ingest/test_parse_pool.py` (one test); new file `tests/ingest/test_parse_child.py`.
- No spec, plan, kickoff or `docs/changes.md` edit, so no CH row is proposed.

## Red runs

R1 (before `parse_child.py` changed). The first run failed only on the new name (`AttributeError: ... has no attribute 'ANSWER_LIMIT_BYTES'`, 3 failed), which shows a new API, not missing behaviour. To show the behaviour red, a copy of the file whose `monkeypatch.setattr` calls use `raising=False` was run against the unchanged code:

```
test_child_answer_past_the_limit_fails_before_it_is_built__ING_103:
  AssertionError: assert {'ok': True, ...': None, ...}} == {'ok': False,...er_too_large'}
test_child_answer_at_the_limit_is_sent_and_one_byte_over_fails__ING_103:
  AssertionError: assert {'ok': True, ...': None, ...}} == {'ok': False,...er_too_large'}
2 failed, 1 deselected in 6.30s
```

The HTML tests, against the unchanged `html.py` and `safe_lxml.py`:

```
7 failed, 2 passed, 38 deselected in 27.68s
test_html_extra_hiding_routes_...        assert 'hidden_dropped=12' in ('hidden_dropped=13',)  (relative box dropped)
test_html_offscreen_is_left_or_top_...  assert ['M1', 'M6', ...', 'M13', ...] == ['M1', 'M6', ...', 'M16', ...]
test_html_unterminated_css_comment_...  assert (92101.79 - 92074.51) < 2.0   (27 s)
test_html_prescan_skips_raw_text_...    RagError ING_PARSE_FAILED at safe_lxml.py:138 (probe refused)
test_html_prescan_follows_the_tokenizer_states_...  RagError at safe_lxml.py:138 (a read case refused)
test_html_prescan_agrees_with_libxml2_...  assert ['<body><p>t<...5 w46 w', ...] == []
test_html_table_positions_count_with_tables_off_...  Failed: DID NOT RAISE RagError
```

The two that passed (`skipped_and_region...` and `escapes_of_its_cells...`) target guards that already exist; their red is the planted faults R-i and R-m. In the tokenizer test, the libxml2 preconditions all held on HEAD; it failed on the pre-scan. Two dictionary rows were added after this run ("after one dash and >" read; "a quote in a comment holding >" refused); their red is faults R3-k and R3-c.

R4 and R8, against the unchanged `markdown.py` and `rtf.py`:

```
test_front_matter_date_raw_text_leaves_out_anchor_and_tag...  AssertionError: date: &d 2024-01-02
test_rtf_bin_data_is_skipped_in_hidden_and_visible_text...    'SECRET-ONE' not in 'A  SECRET-ONE B\n'
2 failed, 50 deselected in 0.11s
```

## Guards and branches, with test and mutant

| Guard (named failure) | Test | Mutant it fails on |
|---|---|---|
| Answer bound counted in bytes, before the whole answer exists (R1) | the three `test_parse_child.py` tests; `test_answer_size_bound__ING_103` | R1-a, R1-b, R1-c, R1-c', R1-d |
| Linear comment strip, open comment to the end (R2) | `css_comment` | R2-a, R2-b |
| Raw-text skip, `/>` honoured (R3) | `prescan_skips` | R3-a, R3-b |
| Comments, `--!>`, `<!-->`, HTML5 white space, end-tag attributes, bogus comments, script escape states (R3, N1) | `tokenizer_states`; `random_pages` | R3-c to R3-k |
| Off-screen rule (R5) | `offscreen_is`; `extra_hiding` | R-a, R-b, R-c, R-d, right, relative, text-indent; "any box, any side" |
| Text of the kept key, after its properties (R4) | `anchor_and_tag` | R-e (new form), R4 |
| Loose skipped and region elements (R6 R-i) | `skipped_and_region` | R-i |
| Cell escapes charged (R6 R-m) | `escapes_of_its_cells` | R-m |
| Positions charged with tables off (R7) | `positions_count_with` | R7 |
| `\binN` data skipped (R8) | `bin_data` | R8 |

## Planted faults

These ran in a scratch worktree of HEAD (`git worktree add --detach <scratch>/fb-u17b-wt HEAD`, removed afterwards) with this batch's five source files and five test files copied in. The imported `retrellysrag` was confirmed to be the worktree's. Command per fault, from `<wt>`: `PYTHONDONTWRITEBYTECODE=1 PYTHONPATH=<wt>/src:<wt> <repo>/.venv/bin/python -m pytest -p no:randomly -p no:cacheprovider -n 0 -q --tb=line <test file> -k <selector>`, with a 300 s limit and one textual edit restored after each fault. The baseline passed for every selector (15 selections).

| Fault (one-line change) | File | Test file, `-k` | Result |
|---|---|---|---|
| R1-a `size > limit` to `>=` | `parse_child.py` | `test_parse_child.py`, `one_byte_over` | 1 failed (`answer_too_large` at exactly the bound) |
| R1-b count `len(piece)` (characters) | `parse_child.py` | same | 1 failed (`{'ok': True ...}` one byte over) |
| R1-c success path back to `_encode` | `parse_child.py` | `past_the_limit or holds_memory` | 2 failed in 12.81 s |
| R1-c' the same | `parse_child.py` | `test_parse_pool.py`, `answer_size_bound` | 1 failed (`assert (0 == 1)`) |
| R1-d `answer_too_large` off `CHILD_CAUSES` | `parse_child.py` | `test_parse_child.py`, `past_the_limit` | 1 failed (cause `exception`) |
| R2-a backtracking `re.sub(r"/\*.*?\*/")` back | `html.py` | `test_html.py`, `css_comment` | 1 failed in 26.24 s (time bound) |
| R2-b an open comment keeps the rest | `html.py` | same | 1 failed (`S1` read) |
| R3-a no raw-text skip (`if True:`) | `safe_lxml.py` | `prescan_skips` | 1 failed (probe refused) |
| R3-b `/>` not honoured | `safe_lxml.py` | same | 1 failed (DID NOT RAISE) |
| R3-c comment ends at the first `>` | `safe_lxml.py` | `tokenizer_states` | 1 failed (DID NOT RAISE) |
| R3-c the same | `safe_lxml.py` | `random_pages` | 1 failed (disagreements listed) |
| R3-d `--!>` does not end a comment | `safe_lxml.py` | `tokenizer_states` | 1 failed |
| R3-e `<!-->` does not end at once | `safe_lxml.py` | same | 1 failed |
| R3-f tag names end at Python's `\s` | `safe_lxml.py` | same | 1 failed |
| R3-g end tags read without attributes | `safe_lxml.py` | same | 1 failed |
| R3-h bogus comments as text | `safe_lxml.py` | same | 1 failed |
| R3-i a script body never escaped | `safe_lxml.py` | same | 1 failed |
| R3-j never double-escaped | `safe_lxml.py` | same | 1 failed |
| R3-j the same | `safe_lxml.py` | `random_pages` | **1 passed**: the 400 random pages do not reach it; the tokenizer test kills it |
| R3-k one dash then `>` ends an escape | `safe_lxml.py` | `tokenizer_states` | 1 failed |
| R-a `<= -OFFSCREEN_PX` to `<` | `html.py` | `offscreen_is` | 1 failed (`M0` read) |
| R-b `em` at 1 px | `html.py` | same | 1 failed |
| R-c `bottom` added to `_OFFSETS` | `html.py` | same | 1 failed (fixed bottom box dropped) |
| R-d `pt` at 1 px | `html.py` | same | 1 failed |
| `right` added to `_OFFSETS` | `html.py` | same | 1 failed |
| `relative` added to `_POSITIONED` | `html.py` | same | 1 failed |
| `text-indent` not read | `html.py` | same | 1 failed |
| any box with a negative `right` hides (changed test) | `html.py` | `extra_hiding` | 1 failed (`hidden_dropped=13`) |
| R-e (new form) a key kept only when its value is plain | `markdown.py` | `test_markdown.py`, `anchor_and_tag` | 1 failed (`1999-12-31`) |
| R4 slice from the node's start mark | `markdown.py` | same | 1 failed (`&d 2024-01-02`) |
| R-i `_loose` reads skipped and region elements | `html.py` | `skipped_and_region` | 1 failed (`NAV-IN-TABLE`) |
| R-m a cell charged without its `\|` escapes | `html.py` | `escapes_of_its` | 1 failed (DID NOT RAISE) |
| R7 positions charged only with tables on | `html.py` | `positions_count_with` | 1 failed (DID NOT RAISE) |
| R8 `\bin` branch off (`if False:`) | `rtf.py` | `test_rtf.py`, `bin_data` | 1 failed (`SECRET-ONE` read) |

The reviewer's R-e fault itself (dropping `not value.style`) is now equivalent: a quoted scalar's token is not plain, so it gives no start and no text. The table's R-e row plants the old regression's form instead. The earlier fault B9 ("`relative` not positioned") now matches the required behaviour (R5).

## Commands run (Python 3.13.18)

| Command | Result |
|---|---|
| `uv run ruff check <the 10 files>` | All checks passed (exit 0) |
| `uv run ruff format --check <the 10 files>` | 10 files already formatted (exit 0) |
| `uv run pytest --suite pipeline -q` | 1598 passed (exit 0), before R1 was parked and again after it was applied |
| `uv run pytest --serial --suite pipeline -q` | 4 passed, 3842 deselected (exit 0), both times |
| `uv run pytest -n 0 tests/ingest/test_parse_child.py tests/ingest/test_child_causes.py tests/ingest/test_parse_pool.py -k "..."` (after R1 was applied) | 22 passed (exit 0) |
| `uv run ruff check` and `ruff format --check` on `parse_child.py`, `test_parse_pool.py` and `test_parse_child.py` (after R1 was applied) | passed; 3 files already formatted |
| `uv run pytest --suite docs -q` | 696 passed (exit 0) |
| `uv run pytest tests/docs/test_publishable.py -n 0 -q` | 167 passed (exit 0) |
| `uv run pytest tests/tools/test_supply_chain.py -q` | 147 passed (exit 0) |
| Scratch differential check, pre-scan against libxml2 2.14.6 (seeds 1 and 7, 50,000 random pages, wider pieces than the test's) | 0 missed bombs, 0 false refusals |
| Scratch timing of the pre-scan | 10 MB of ordinary markup in 0.15 s; the reviewer's adversarial forms under 0.01 s; 400,000 script pairs in 0.48 s; escaped and double-escaped dash and tag runs of 1.5 to 2 MB in about 0.2 s |

Other batches work in this tree, so I did not run the whole tree (`uv run pytest`), and I did not run Python 3.12 (the coordinator runs it). `ruff check` on `tests/ingest` reports one E501 in `tests/ingest/parsers/test_office_work.py`, which is FB-U16d's file and was not touched here.

## New findings

| ID | Finding | Action |
|---|---|---|
| N1 | **The HEAD pre-scan let an attribute bomb through.** A quote inside text that libxml2 does not read as markup opened a "quoted value" in the scan and hid a real tag that followed. Probes at HEAD accepted a 30,000-attribute tag (0.5 s in libxml2; 100,000 takes 14 s): `<!-- <a b=" -->BOMB"`, `<script>x<a b="</script>BOMB"`, `<!DOCTYPE html <a b=">BOMB"`, `<?x <a b=">BOMB"`. Python's `\s` also counts the vertical tab and the no-break space as white space where libxml2 does not, which gives the same desync (`<p\x0ba="x>BOMB"`). Skipping raw-text bodies (R3) without following comments would have added a new bypass (`<!-- <script> --> BOMB </script>`). So R3 is implemented as a scan that follows the tokenizer. Every form is in `TOKENIZER_REFUSED` | Fixed under R3. This is a must-fix-class defect found in the last round: by the audit's rule it goes to the owner for review |
| N2 | A malformed tagged scalar in Markdown front matter makes PyYAML raise outside the caught classes: `date: !!timestamp 2024-01-02 10:00` raises `AttributeError`, `flag: !!bool maybe` raises `KeyError`. The document then fails, though the module says front matter never fails it (`front_matter_unreadable`). Same at HEAD (`_load_front` catches `yaml.YAMLError, ValueError, RecursionError, OverflowError`) | Not fixed (outside the audit). Proposed: catch the constructor's `AttributeError` and `KeyError` around the load, with a test for each form |
| N3 | The pure-Python `iterencode` that R1 requires costs about 10 times `json.dumps` (54 MB answer: 1.18 s against 0.12 s). It is bounded by the 64 MiB cap | Note. If throughput matters, encoding each block with the C encoder while counting would be faster with the same bound |
| N4 | The pre-scan follows libxml2 2.14's tokenizer (the bundled 2.14.6 here; the `lxml>=6.2.1` wheels bundle 2.14). An `lxml` built against another libxml2 could tokenize differently | Note for the spec pass (perhaps check `etree.LIBXML_VERSION`) |
| N5 | `striprtf` itself does not skip `\bin` data. With the data kept in the source as R8 says, the library can still misread a data brace (the third R8 case loses the text after it). Hidden text no longer leaks | Note |

## Deviations and assumptions

1. `ANSWER_LIMIT_BYTES` is defined twice (`parse_child` and `parse_pool`, both 64 MiB), with a test that checks they are equal. The dispatch: "Import the limit from parse_pool ... if that does not create an import cycle; otherwise define it once in a shared place." It does create a cycle, and defining it once would mean editing `parse_pool.py`, which FB-U18b owns. Proposed follow-up for its owner: `ANSWER_LIMIT_BYTES = parse_child.ANSWER_LIMIT_BYTES` in `parse_pool.py`.
2. R3 goes beyond "skip raw-text bodies": comments, doctypes, bogus comments, end tags and HTML5 white space are followed too, because N1 shows a skip is safe only when the scan stays in step with the tokenizer everywhere. End tags are tokenized but not counted, since libxml2 parses their attributes in linear time (30,000 in 0.001 s).
3. R5 follows the audit: "`absolute` or `fixed` with `left` or `top` at or below -1000 px (after unit conversion), or `text-indent` at or below -1000 px." `text-indent` uses the same unit table (px, pt, em, rem, bare number), whatever the position.
4. R8 keeps the data in the output unchanged, as the reviewer suggested ("keeping them in the output unchanged"), in hidden text too.
5. `tests/ingest/test_parse_pool.py` is outside the files named in the dispatch, but one assertion there states the child's old behaviour. The coordinator cleared the edit.

## Proposed for spec pass 2 (no spec edited here)

- ING-095 / ING-333: the off-screen rule of R5, including `text-indent`; `bottom`, `right` and `relative` read and named as limits.
- Spec 03 section 8.3, HTML row: `template` counted as hidden (U17-R9).
- ING-103: the child's answer bound (`answer_too_large` raised in the child), and the pre-scan following libxml2 2.14's tokenizer.

## Not completed

- Nothing in scope is left. Outside scope: N2 is not fixed, and the follow-up of deviation 1 (one definition of `ANSWER_LIMIT_BYTES`) belongs to `parse_pool.py`'s owner.
