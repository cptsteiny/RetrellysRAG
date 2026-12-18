# M1 P2 Task 20: Markdown, RTF, CSV, JSON, YAML, plain text

Task: Task 20 of `docs/plans/2026-12-10-m1-p2-ingestion.md` (wave 6, review unit U17).
Requirements: ING-111, DAT-126 (plan); also covered here: ING-103, ING-104, ING-105, ING-110,
ING-140, ING-170/ING-181/ING-183 (what the metadata step reads), DAT-003. Suite: `pipeline`.
Nothing committed. Plain text (`parsers/text.py`, Task 15) is reused unchanged.

## Handed-over items

| Item | How it was met | Test |
|---|---|---|
| DAT-126 for text formats: extracted text is the decoded file text with `\n`, lines are the file's | Every parser supplies `ParseResult.text`; block offsets slice to the block's text (the assembler is run in every test) | `test_text_formats_keep_file_text_and_lines__ING_111__DAT_126` (5 formats x 3 line endings; marker lines from the fixture, not the assembler), `..._mixed_endings_and_bom__...` |
| A malformed file per parser | JSON, YAML, RTF: `ING_PARSE_FAILED` with an allow-listed `detail.cause`; CSV, Markdown front matter: documented fallback with a warning | `test_malformed_text_formats_fail_or_fall_back__ING_103` and each file's own tests |
| DAT-003 for every supplied field | Markdown front matter: `title`, `author`, `RawDate` (`date`, `created`, `updated`, `modified`), `properties` by exact key. JSON, YAML, CSV, RTF supply none (nothing in the data names one; ING-170's sources do not list them), tested as null | `test_front_matter_supplies_title_author_dates_tags__DAT_003`, `test_front_matter_feeds_the_metadata_step__...` (runs `extract_metadata`), `test_json_yaml_blocks_...` and `test_rtf_paragraphs_offsets_only__DAT_126` (nulls) |
| Hand-off from Task 25: front matter keys in `properties` by exact names | Done; `extract_metadata` reads `version`, `project`, `tags`, `keywords` and the title from them | the metadata test above (title, author, scope hints `metadata` origin, tags, `frontmatter` candidates, first line after front matter) |
| Markdown tables carry the file's lines as block text | Yes; the grid is on `Block.table` | `test_markdown_front_matter_code_and_pipe_tables__ING_110`, `test_markdown_pipe_table_is_a_table_with_a_cell_grid__ING_140` |
| Static import, library imported inside `parse`, parsing in the child only | `parsers/__init__.py` already has the four cases; the modules import nothing third-party at load | `test_parser_modules_import_no_third_party_library_at_load__ING_103`, `test_text_format_parsers_run_in_the_real_pool_child__ING_103` (slow) |

## Files

Created: `src/retrellysrag/ingest/parsers/markdown.py`, `rtf.py`, `csv.py`, `structured.py`
(JSON and YAML); `tests/ingest/parsers/test_text_formats.py`, `test_markdown.py`, `test_rtf.py`,
`test_csv.py`, `test_structured.py`. No other file changed. `parsers/__init__.py` had the
registry cases; no dependency added (`markdown-it-py`, `python-frontmatter`, `striprtf`,
`ruamel.yaml` are already in `pyproject.toml` and `uv.lock`; `pyyaml` is `python-frontmatter`'s
own dependency, imported only for its exception class).

## Requirement IDs now covered by passing tests

ING-100 (parser name and version), ING-103 (malformed files, parse in the real child), ING-104
(decode counts), ING-105 (determinism), ING-110 and ING-111 (offsets into supplied text), ING-112
(table numbering, Markdown), ING-140 (cell grid: Markdown, CSV), ING-160 (front matter date text),
ING-170/ING-181/ING-183 (read from `properties`), DAT-003, DAT-101, DAT-126, SEC-305 (YAML tags
never built). Counts: 69 test functions (`test_text_formats.py` 7, `test_markdown.py` 23, `test_rtf.py` 10,
`test_csv.py` 10, `test_structured.py` 19), 123 items collected with parametrization.

## Red run (step 1)

Before any source file existed (`uv run pytest -n 0 <the five files>`): `111 failed, 4 passed`.
The failures are `RagError: ING_UNSUPPORTED_FORMAT` (81, the registry has no module for
`markdown`, `rtf`, `csv`, `json`, `yaml`), `assert 'ING_UNSUPPORTED_FORMAT' == 'ING_PARSE_FAILED'`
(26, the malformed-file tests) and one `ImportError: cannot import name 'markdown'`. The four
passes were plain-text fixtures. This shows the formats were not parsed, and that the failing
assertion for a malformed file is the right code once the parsers exist (planted faults below
show each behaviour red).

## Error classes (boundaries this task adds)

| Boundary | Error | Class |
|---|---|---|
| `parse` in the child (all five) | any exception | `ING_PARSE_FAILED` by the child (ING-103) |
| JSON | `json.JSONDecodeError`, own syntax errors, empty file | fail, `cause=malformed_json` (+ line, column) |
| JSON, YAML | `RecursionError` | fail, `cause=too_deep` |
| YAML | `ruamel.yaml.error.YAMLError` | fail, `cause=malformed_yaml` |
| RTF | no `{\rtf` header | fail, `cause=not_rtf` |
| RTF | `ValueError` from `striprtf` (code point outside Unicode; a real input) | fail, `cause=malformed_rtf` |
| RTF | unbalanced groups | read, warning `rtf_unbalanced_groups` |
| CSV | `csv.Error` (unterminated quote, text after a closing quote, field over the size limit) | fallback to paragraphs, warning `csv_not_parsed` |
| CSV | ragged record | kept, warning `csv_ragged_rows=<n>` |
| Markdown front matter | `yaml.YAMLError`, `ValueError`, `RecursionError`, `OverflowError`, not a mapping | flagged block kept, warning `front_matter_unreadable` |
| Markdown front matter | value not JSON, or over its node budget | property dropped, warning `front_matter_dropped=<n>` |
| every classifier | any other exception | propagates (tested with a patched library in each file: `test_unlisted_library_error_is_not_swallowed__ING_103`) |

## Guards and planted faults

Method: a scratch worktree of `HEAD` (`git worktree add --detach`), my five parser/test files
copied in (plus the working tree's `metadata.py`, which the metadata test needs), one fault
applied to a copy, `python -m pytest -n 0 -x <test files>` with that tree's `src` first on the
path, then restored; the worktree is removed. Every row below ran and failed (exit 1) on the
named test; no row is "not run". The first batch ran in a path another agent also used
(`scratchpad/wt`); I re-ran all of it in a private worktree with the same results.

| Guard or branch | Fault (one-line change) | Fails on |
|---|---|---|
| Front matter needs a closing fence | unclosed returns the rest as front matter | `test_unclosed_front_matter_is_not_front_matter__ING_103` |
| Value budget of 10,000 nodes (alias bomb) | `MAX_VALUE_NODES = 100_000` | `test_front_matter_alias_bomb_is_bounded__ING_103` |
| Total budget of 100,000 nodes | `MAX_TOTAL_NODES = 10_000_000` | `test_front_matter_total_budget_is_bounded__ING_103` |
| Non-finite float dropped | check removed | `test_front_matter_values_are_json_safe__ING_101` |
| Unreadable front matter is not a failure | `yaml.YAMLError` not caught | `test_unreadable_front_matter_keeps_its_block_and_reports__...` |
| `native.front_matter` flag | flag removed | `test_markdown_front_matter_code_and_pipe_tables__ING_110` |
| Title is text or a number, not a boolean | `bool` allowed | `test_front_matter_title_is_given_only_when_it_is_text_or_a_number__DAT_003[title: true-None]` |
| Block starts at its first non-blank character | indentation kept | `test_markdown_front_matter_code_and_pipe_tables__ING_110` |
| List item = marker and first paragraph | branch disabled | same test |
| Table header row count | `header_rows` 0 | `test_markdown_pipe_table_is_a_table_with_a_cell_grid__ING_140` |
| Fence language | `code_language=None` | `test_markdown_front_matter_code_and_pipe_tables__ING_110` |
| Date raw text as written | ISO text instead | `test_front_matter_dates_keep_their_source_text__ING_160` |
| `\r` normalised | `\r` not replaced | `test_text_formats_keep_file_text_and_lines__ING_111__DAT_126[markdown-cr]` |
| RTF `not_rtf` | check removed | `test_not_rtf_is_a_parse_failure__ING_103` |
| RTF `ValueError` class | catches `KeyError` instead | `test_rtf_library_value_error_is_a_parse_failure__ING_103` |
| RTF `\binN` is data | skip removed | `test_rtf_binary_run_does_not_count_braces__ING_103` |
| RTF escaped brace | not skipped | `test_rtf_with_unbalanced_groups_is_read_with_a_warning__ING_103` |
| RTF negative depth | early return removed | same test (`}}{` form) |
| RTF replaced count; strict errors | count x0; `errors="strict"` | `test_rtf_decoding_counts_replaced_sequences__ING_104` |
| RTF line breaks from `\'0d` | no normalisation | `test_rtf_hex_escaped_line_breaks_become_newlines__DAT_101` |
| CSV delimiter detection | always comma; tie to fewer fields | `test_tsv_and_other_delimiters_are_detected__ING_140` |
| CSV strict reader | `strict=False` | `test_malformed_csv_falls_back_to_paragraphs__ING_103[...unterminated quote]` |
| CSV ragged count; blank lines; grid on first block only; row range; fallback capabilities; multi-line record end; header flag | each removed or changed | `test_csv_ragged_rows_are_kept_and_counted__ING_103`, `test_csv_header_only_and_blank_lines__ING_140`, `test_csv_one_table_records_and_native_rows__ING_140` (grid, row range, record end, header), `test_malformed_csv_falls_back_to_paragraphs__ING_103` (capabilities) |
| JSON pointer escape; trailing data; trailing comma; key must be text; colon; empty file; `too_deep`; key surrogates | each removed | `test_json_yaml_blocks_per_key_with_pointer_and_mark__DAT_126`, `test_invalid_json_is_a_parse_failure__ING_103[...]` (4 cases), `test_json_nesting_beyond_the_recursion_limit_is_a_parse_failure__ING_103`, `test_lone_surrogates_in_keys_are_replaced__ING_101` |
| YAML alias value, alias item, alias key | marks of the anchor used | `test_yaml_blocks_per_key_with_mark__DAT_126`, `test_yaml_alias_items_and_keys_keep_exact_offsets__DAT_126` |
| YAML `YAMLError` class; trailing blanks stripped; document number; column; non-scalar key | each changed | `test_invalid_yaml_is_a_parse_failure__ING_103`, `test_yaml_blocks_per_key_with_mark__DAT_126`, `test_yaml_documents_sequences_and_scalars__DAT_126`, `test_yaml_complex_key_has_a_block_without_a_key_path__DAT_126` |
| YAML values never built (alias bomb) | `yaml.load` and a walker that expands up to 60 million nodes | `test_yaml_values_are_never_constructed__ING_103` |
| Umbrella test | CSV `strict=False`; YAML class; RTF balance check removed | `test_malformed_text_formats_fail_or_fall_back__ING_103` (each) |

Limit: `test_yaml_alias_bomb_is_read_without_expansion__ING_103` has a 10 s bound that the
expanding fault did not exceed on this machine (it passed with the fault at 2.8 s), so it is a
smoke check of the result's size; the constructor-refusing test is the one that carries the
property. No test changed form (all tests are new).

## Commands and results

- `uv run pytest -n 0 <the five files>`: 123 passed (Python 3.13).
- `uv run pytest <the five files>` (parallel): passed. `uv run --isolated --python 3.12 pytest
  <the five files>`: passed. `uv run pytest --serial` on `test_text_formats.py`: no serial test
  (none marked; 0 selected).
- `uv run ruff check` and `uv run ruff format --check` on my nine files: clean. (A repo-wide
  `ruff check` reports 3 errors in `parsers/code.py`, another agent's file.)
- `uv run pytest --suite pipeline`: 1255 passed, 18 failed; all 18 are in
  `tests/ingest/parsers/test_office.py` (`_Overrun`, range-bound tests), where `office.py` and its
  test file carry uncommitted changes by another agent. Not mine, not touched. I did not run the
  whole tree (other agents are working in parallel).
- Slow tests (marked `slow`): `test_text_format_parsers_run_in_the_real_pool_child__ING_103`,
  `test_parser_modules_import_no_third_party_library_at_load__ING_103`,
  `test_alias_bomb_and_hostile_files_stay_inside_the_child__ING_103`. Slowest unmarked: 0.5 s
  (100,000-deep YAML refusal).
- `uv run pytest tests/docs/test_publishable.py -n 0`: 167 passed (after the report was written).

## Design decisions and assumptions (each reads a spec text)

1. **CSV blocks are records** (spec 03 section 8.3: "One table; blocks are records; `native` row
   range and column names"). Each record is one `table` block with the file's lines of it;
   `table_id` `t1` on all; the full cell grid on the first block only (`table=None` on the rest);
   `native` is `{"row_range": [n, n], "columns": [...]}`, `n` the 1-based record number, header 1.
   The alternative reading (one block holding the whole file) was rejected because it loses the
   exact record offsets for records that span lines. **Tasks 23 and 24 must take the grid from the
   first block that has a given `table_id`.** Markdown, like Office, has one block per table with
   its grid.
2. **The first CSV record is the header** (`header_rows=1`). The file does not say; a sniffer
   would guess (DAT-003). A headerless CSV gets its first data row as column names.
3. **CSV and TSV share `format_id` `csv`**, and a parser sees only bytes, so the delimiter is
   detected from the first 30 lines among `,` tab `;` `|` (module docstring); a one-column file
   is comma-separated.
4. **Ragged CSV is a kept result with a warning**, not a failure (plan: "parse failure or the
   documented fallback"); an unparsable CSV (`csv.Error`) falls back to plain-text paragraphs
   with `csv_not_parsed` and no table.
5. **RTF paragraphs split at blank lines** as spec 03 says; `\par` alone gives a newline, so a
   file separated only by `\par` is one block. Title, author and dates of RTF are not supplied
   (not ING-170 sources). `_paragraphs` is imported from `parsers/text.py` (a private name; the
   brief said to reuse it and not to edit that file).
6. **Front matter is YAML `---` only.** `python-frontmatter` 1.3's TOML handler is `None` here
   (no `toml` package), and JSON front matter is not used by the spec. Unreadable front matter is
   still a flagged block (so the first-line title rule skips it) with a warning.
7. **Properties are JSON values** (a date is its ISO text, keys are text, non-JSON values and
   over-budget values dropped and counted). Budgets (10,000 nodes per value, 100,000 per
   document) are `[CAL]` values of mine, not in a spec; they are module constants.
8. **Markdown blocks**: headings hold only the heading's text; list item = marker and first
   paragraph; fenced code includes its fence lines; HTML blocks and block-quote paragraphs are
   `paragraph` blocks with their markers; link reference definitions and thematic breaks are not
   blocks (their characters stay in the extracted text). `ingest.special.tables` is not read here
   (like the Office parsers; spec 03 ING-131 is Task 23's).
9. **JSON/YAML blocks are `paragraph`**; array elements and non-text YAML keys have
   `heading_path=()`. `native` keys: `json_pointer`; `yaml_mark` (`line`, `column`, 1-based, from
   the file's `\n`s and code points) and `yaml_document`. YAML is composed, never constructed, so
   an alias bomb and a tag cost the size of the file; a `key: *alias` block takes its end from the
   text after the key.
10. **Public helper** `markdown.parse_text(text, warnings=())` is for Task 21's notebook parser
    (text already decoded and normalised).
11. Parser names: `markdown-it-py`, `striprtf`, `csv`, `json`, `ruamel.yaml` (what
    `ingest.parsers.<format_id>` pins name); the version holds the installed library versions
    (`python-frontmatter` too for Markdown).

## Not done or not run

- Python 3.12 passes on the five files only; the coordinator runs the full 3.12 and serial passes.
- No requirement text, spec, plan or kickoff was edited, so no CH row is proposed.
