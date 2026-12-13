# M1 P2 Task 15: block model, assembler, decoding, registry, plain text

Plan: `docs/plans/2026-12-10-m1-p2-ingestion.md`, Task 15 (choice 7, Interfaces). Review unit U6.
The work was cut by a session limit after `parsers/__init__.py` was written and resumed from
the files on disk; nothing was lost (checked with `git status` and the file sizes).

## Handed-over item

| Item | How it is met | Test |
|---|---|---|
| T9-1 (kickoff, "Deferred findings"): register `ingest.parsers.<format_id>` with a `<format_id>` checker over the format table's ids (CFG-043, CFG-104) | `config/registry.py` gains the `format_id` placeholder; its check reads `retrellysrag.ingest.formats.FORMAT_IDS` through a **lazy import** inside the check (`_is_format_id`), so loading the registry imports nothing of `retrellysrag.ingest`. `keys_ingest.py` registers the key: text, layers user and corpus, class B, aq n, takes effect at the next job, default `Derived("unset", ...)` (no pin), as spec 12 section 5.3 and spec 03 section 20 state | `tests/config/test_keys_ingest.py::test_parser_pin_keys_accept_each_format_id__CFG_043__CFG_104`, the exit test: all 32 ids of ING-100 (with `code:<language>` expanded by ING-117) are accepted, at the user and corpus layers, from a config file too; `PDF`, `docx2`, `code:cobol`, `code`, `code:`, `code:<language>` and `<format_id>` are `CFG_KEY_UNKNOWN`. `test_config_registry_imports_no_ingest_module_at_load__CFG_043` keeps the import lazy |

A lazy import rather than a plain id tuple: `FORMAT_IDS` is still one tuple in `formats.py`, but
any import of `retrellysrag.ingest.formats` runs the `ingest` package's `__init__`, which imports
`commit` and `propagate` and through them storage. A top-level import in `config/registry.py`
is an import cycle (mutant C5 below fails collection with "partially initialized module").

## Files

Created: `src/retrellysrag/ingest/blocks.py`, `assemble.py`, `decode.py`, `formats.py`,
`parsers/__init__.py`, `parsers/text.py`; `tests/ingest/test_assemble.py`, `test_decode.py`,
`tests/ingest/parsers/test_registry.py`, `test_text.py`.

Changed: `src/retrellysrag/config/registry.py` (the placeholder and its docstring),
`src/retrellysrag/config/keys_ingest.py` (the key and its docstring),
`tests/config/test_keys_ingest.py` (the two T9-1 tests; the pending-key exclusion removed; the
key's derived default added to `DERIVED_ROWS`; the CFG-100 lookup made pattern-aware),
`tests/support/spec_tables.py` (`INGEST_SPEC`, `ingest_extensions()`, `ingest_format_ids()`;
the key added to `P2_INGEST_KEYS`), and `tests/config/test_registry.py`, which the dispatch did not
list (see Deviations 1).

New types and names later tasks use: `Block` (with `figure`, `ocr_confidence`, `line_start`,
`line_end`), `Region`, `TableGrid`, `TableCell`, `Figure`, `RawDate`, `Box`, `BlockKind`,
`SourceKind`, `ParseStatus`, `BLOCK_KINDS`, `SOURCE_KINDS`, `PARSE_STATUSES`, `CAPABILITY_NAMES`,
`to_json`, `from_json` (`blocks.py`); `Assembled` (with `line_count`), `assemble`, `line_count`
(`assemble.py`); `decode` (`decode.py`); `FormatEntry`, `FORMATS`, `FORMAT_IDS`, `CAPABILITIES`,
`SNIFF_RULES`, `PARSE_KEY_PREFIXES`, `pin_key`, `ParseOptions` (with `get`, `to_json`,
`from_json`), `IngestSettings` (with `get`, `from_view`, `parse_options`), `CorpusHandle`
(with `settings()`) (`formats.py`); `Parser`, `ParserExtra`, `ParserChoice`, `ENTRY_POINT_GROUP`,
`registry`, `choose_parser`, `parser_for` (`parsers/__init__.py`); `TextParser`,
`create_parser` (`parsers/text.py`).

## Requirements covered by passing tests

ING-100, ING-101, ING-102, ING-104, ING-105, ING-110, DAT-100, DAT-101 (kept), DAT-104, DAT-124;
also ING-111 and DAT-126 for plain text (Task 20 covers the other text formats) and CFG-043 and
CFG-104 for `<format_id>` (T9-1).

| Test | Requirement |
|---|---|
| `tests/ingest/test_assemble.py::test_blocks_joined_by_blank_line_lists_and_rows_by_newline__ING_110` | ING-110 |
| `test_assemble.py::test_supplied_text_offsets_are_kept_and_checked__ING_110` | ING-110 |
| `test_assemble.py::test_offsets_are_code_points__DAT_100` | DAT-100 |
| `test_assemble.py::test_lines_one_based_inclusive_with_only_newline__DAT_101` | DAT-101 |
| `test_assemble.py::test_line_count_follows_dat_104_rule__DAT_104` (5 cases, against `storage.chunks.line_count_of`) | DAT-104 |
| `test_assemble.py::test_converted_format_lines_refer_to_extracted_text__DAT_124` | DAT-124 |
| `tests/ingest/test_decode.py::test_bom_chooses_the_codec_and_is_dropped__ING_104` (5 marks) | ING-104 |
| `test_decode.py::test_decoding_bom_utf8_then_charset_normalizer__ING_104` | ING-104 |
| `test_decode.py::test_undecodable_bytes_become_replacement_and_are_counted__ING_104` | ING-104 |
| `test_decode.py::test_bytes_no_detector_reads_fall_back_to_counted_utf8__ING_104` | ING-104 |
| `test_decode.py::test_counting_handler_does_not_leak_between_calls__ING_104` | ING-104 |
| `tests/ingest/parsers/test_registry.py::test_registry_covers_every_format_id__ING_100` | ING-100, ING-117's extensions |
| `test_registry.py::test_registry_holds_formats_whose_parser_module_exists__ING_100` | ING-100, choice 7 |
| `test_registry.py::test_every_table_module_has_a_static_import__ING_100__SEC_305` | ING-100, SEC-305 |
| `test_registry.py::test_unknown_format_is_unsupported__ING_100` | ING-100 |
| `test_registry.py::test_import_scan_forms_and_limits__ING_101` | ING-101 (the scan's forms and limits) |
| `test_registry.py::test_parser_protocol_returns_only_own_types__ING_101` | ING-101, MST-041 |
| `test_registry.py::test_pinned_parser_and_entry_point_extra__ING_102` | ING-102 |
| `test_registry.py::test_pins_and_switches_come_from_the_settings__ING_102` | ING-102 |
| `test_registry.py::test_extra_that_fails_to_load_degrades_and_others_propagate__ING_102` | ING-102, MST-102 |
| `test_registry.py::test_same_bytes_same_result__ING_105` (`slow`: two child Pythons, `PYTHONHASHSEED` 1 and 2) | ING-105 |
| `tests/ingest/parsers/test_text.py::test_plain_text_paragraph_offsets__ING_110` | ING-110 |
| `test_text.py::test_plain_text_keeps_file_text_with_newline_endings__ING_111__DAT_126` | ING-111, DAT-126 |
| `test_text.py::test_plain_text_empty_whitespace_and_replacements__ING_104__ING_110` | ING-104, ING-110 |
| `tests/config/test_keys_ingest.py::test_parser_pin_keys_accept_each_format_id__CFG_043__CFG_104` | CFG-043, CFG-104 (T9-1) |
| `test_keys_ingest.py::test_config_registry_imports_no_ingest_module_at_load__CFG_043` | CFG-043 (the lazy import) |

That is 26 new test functions: 24 under `tests/ingest` (32 collected items with the parameters)
and 2 under `tests/config`. Only the ING-105 test is marked `slow`, because it starts child processes. It takes
0.2 s locally. Every other new test is under 0.05 s.

## Red run (step 1)

The red run used stub modules that held the planned API but none of the behaviour, so it failed
on behaviour, not on imports: `assemble` returned the empty text, `decode` decoded Latin-1,
`FORMATS` was empty, `choose_parser` always raised `ING_UNSUPPORTED_FORMAT`, `to_json` returned `{}`,
and the registry had no `<format_id>` placeholder or key. Command:
`uv run pytest -n 0 -p no:randomly <the four ingest test files> tests/config/test_keys_ingest.py tests/config/test_registry.py -q -rfE`.
Result: `31 failed, 49 passed`. The failures:

- `test_assemble.py`, all 10 items. For example `AssertionError: assert '' == 'Title\n\nFir... x |\n\nalone'`, and in the line counts `assert 0 == 2`.
- `test_decode.py`, all 9 items. For example `assert ('ï»¿hÃ©llo ð...ine two\n', 0) == ('héllo 😀\nline two\n', 0)` and `assert ('ï»¿ÿ', 0) == ('�', 1)`.
- `test_registry.py`, 7 items: `test_registry_covers_every_format_id__ING_100` (`assert [] == ['code:bash', ...]`), `test_registry_holds_formats_whose_parser_module_exists__ING_100` (`assert 'text' in {}`), `test_parser_protocol_returns_only_own_types__ING_101` (the round trip gave the empty result), the three ING-102 tests (`ING_UNSUPPORTED_FORMAT` from the stub; `assert None == 7` for the settings), and `test_same_bytes_same_result__ING_105` (`assert {'text'} <= set()`).
- `test_text.py`, all 3 items (`ING_UNSUPPORTED_FORMAT`: no text parser).
- `test_keys_ingest.py::test_ingest_keys_match_spec_12_table__CFG_060` (the registered set lacks the key) and `test_parser_pin_keys_accept_each_format_id__CFG_043__CFG_104` (`lookup("ingest.parsers.text")` is `None`).

Four new tests passed on the stubs, as negatives and guards do: `test_unknown_format_is_unsupported__ING_100` (the stub refuses everything), `test_import_scan_forms_and_limits__ING_101` (it tests the scan in the test module), `test_config_registry_imports_no_ingest_module_at_load__CFG_043` and `test_placeholders_of_later_milestones_are_refused`. Each is shown to fail on a planted fault below.

The static-loader test, `test_every_table_module_has_a_static_import__ING_100__SEC_305`, was
added after the full run caught the dynamic import (Deviations 2). Its first red was
`StopIteration` (no `_load_module` yet). The behaviour red was the SEC-305 scan:
`tests/tools/test_supply_chain.py::test_runtime_never_installs_or_execs_fetched_code__SEC_305`
failed with `'__init__.py:110: import_module outside engine/'`.

## Guards and branches, tests and mutants

Every mutant is a one-line change (a line removed, or one line replaced) in `src/`. Each ran in a
scratch worktree of HEAD with this task's files copied in. The test named was run with the
project's interpreter, `PYTHONPATH` set to the worktree's `src` and root, and bytecode writing
off:
`PYTHONPATH=<wt>/src:<wt> PYTHONDONTWRITEBYTECODE=1 .venv/bin/python -m pytest -n 0 -p no:cacheprovider -q <test>`.
The runner restored each file after its mutant. The baseline with no mutant gave `33 passed`.
The final run was on the files as handed back. All 53 mutants are killed, none survived, and every
one applied. The first run had found two survivors (A7, A11), which led to stronger tests, and one
mutant written so that it matched two places (A4); the final run is clean. The worktrees were
removed afterwards.

| Guard or branch (named failure) | Test | Mutant | Result |
|---|---|---|---|
| List items joined by `\n` (ING-110) | `test_blocks_joined_by_blank_line_lists_and_rows_by_newline__ING_110` | A1 list clause `if False:` | fails |
| Rows of one table joined by `\n` | same | A2 `and False` for the same `table_id` | fails |
| A block's `\r\n` and `\r` become `\n` (DAT-101) | same | A3 `_normalize` returns its input | fails |
| An empty block adds no separator | same | A4 `if not text:` → `if False:` in `_build` | fails |
| Supplied offsets must hold the block's text | `test_supplied_text_offsets_are_kept_and_checked__ING_110` | A5 the slice check removed | fails |
| A supplied text with `\r` is refused | same | A6 the `\r` check removed | fails |
| Supplied offsets outside the text, or start after end, are refused | same | A7 the range check removed | fails (after the two empty-block cases were added) |
| Offsets in code points (DAT-100) | `test_offsets_are_code_points__DAT_100` | A8 `char_end` in UTF-16 units | fails |
| Line numbers kept within `line_count` (DAT-104) | `test_line_count_follows_dat_104_rule__DAT_104` | A9 no clamp | fails |
| Last line from `end - 1` (inclusive end) | `test_lines_one_based_inclusive_with_only_newline__DAT_101` | A10 `line_of(end)` | fails |
| Only `\n` breaks a line | same | A11 `\v`, `\f`, U+2028 and U+0085 break lines | fails (after the test put a second block below) |
| `line_count` rule (DAT-104) | `test_line_count_follows_dat_104_rule__DAT_104` | A12 `count("\n") + 1` | fails |
| The empty text's blocks have no lines | same | A13 the `last == 0` branch removed | fails |
| Lines are 1-based | DAT-101 and DAT-124 tests | A14 0-based | both fail |
| BOM dropped (ING-104) | `test_bom_chooses_the_codec_and_is_dropped__ING_104` | D1 the BOM is kept | fails |
| UTF-32 LE mark tried before UTF-16 LE | same | D2 the UTF-32 LE row deleted | fails |
| UTF-8 before any guess | `test_decoding_bom_utf8_then_charset_normalizer__ING_104` | D3 the guess is consulted first | fails |
| `charset-normalizer` used | same | D4 always UTF-8 | fails |
| Replacements counted | `test_undecodable_bytes_become_replacement_and_are_counted__ING_104` | D5 `+= 0` | fails |
| A U+FFFD in the file is not counted | same | D6 count the U+FFFD in the output | fails (after a BOM case was added) |
| Each call has its own tally | `test_counting_handler_does_not_leak_between_calls__ING_104` | D7 one shared tally | fails |
| No guess: counted UTF-8 | `test_bytes_no_detector_reads_fall_back_to_counted_utf8__ING_104` | D8 Latin-1 fallback | fails |
| A blank line holds only whitespace | `test_plain_text_paragraph_offsets__ING_110` | T1 `if line:` | fails |
| Text parser normalizes `\r` (ING-111) | `test_plain_text_keeps_file_text_with_newline_endings__ING_111__DAT_126` | T2 no normalization | fails |
| Replacement count reported | `test_plain_text_empty_whitespace_and_replacements__ING_104__ING_110` | T3 no warning | fails |
| Text parser decodes through `decode` | ING-111 test | T4 `data.decode("utf-8", "replace")` | fails |
| Determinism across hash seeds (ING-105) | `test_same_bytes_same_result__ING_105` | T5 warnings from a set of six strings | fails |
| Every format id in the table | `test_registry_covers_every_format_id__ING_100` | F1 `rtf` row deleted | fails |
| Extensions of ING-117 | same | F2 `.htm` dropped | fails |
| Capabilities (ING-146: no PDF tables) | same | F3 `has_tables` on PDF | fails |
| Secret settings stay in the parent | `test_pins_and_switches_come_from_the_settings__ING_102` | F4 prefix `ingest.` | fails |
| Pins read from the settings | same | F5 `pinned = None` | fails |
| `ParseOptions.from_json` checks pins | `test_pinned_parser_and_entry_point_extra__ING_102` | F6 a pin value not checked | fails |
| Registry holds only installed modules (choice 7) | `test_registry_holds_formats_whose_parser_module_exists__ING_100` | P1 every format | fails |
| Unknown format refused | `test_unknown_format_is_unsupported__ING_100` | P2 falls back to text | fails |
| Pin honoured (ING-102) | ING-102 pin test | P3 `pin = None` | fails |
| Extra only while its switch is on | same | P4 `if True:` | fails |
| Extra only for its formats | same | P5 `if True:` (the pdf-only extra's name sorts first) | fails |
| Missing pin reported (MST-102) | same | P6 the warning is dropped | fails |
| `ImportError` of an extra degrades | `test_extra_that_fails_to_load_degrades_and_others_propagate__ING_102` | P7 `except LookupError` | fails |
| Other errors of an extra propagate | same | P8 `except Exception` | fails |
| A non-`ParserExtra` entry point is skipped | same | P9 the type check removed | fails |
| No parser library outside `parsers/` (ING-101) | `test_parser_protocol_returns_only_own_types__ING_101` | B1 `import pypdf` in `assemble.py` | fails |
| `to_json` refuses foreign types | same | B2 `return value` | fails |
| A boolean is not an integer | same | B3 bool accepted | fails |
| Unknown fields refused | same | B4 subset check | fails |
| Unknown capability refused | same | B5 `if False:` | fails |
| `<format_id>` matches only format ids (CFG-043) | `test_parser_pin_keys_accept_each_format_id__CFG_043__CFG_104` | C1 `return True` | fails |
| Case-sensitive (CFG-043) | same | C2 `.lower()` | fails |
| Key registered | that test and `test_ingest_keys_match_spec_12_table__CFG_060` | C3 the key row deleted | both fail |
| Layers user and corpus | same two | C4 `layers=_USER` | both fail |
| Lazy import of the format table | `test_config_registry_imports_no_ingest_module_at_load__CFG_043` | C5 a top-level import after the imports | error at collection (import cycle) |
| same | same | C6 a top-level import at the end of the file (no cycle) | fails on its assertion |
| Static import of each table module (SEC-305) | `test_every_table_module_has_a_static_import__ING_100__SEC_305` | L1 the `rtf` case deleted | fails |
| No import by computed name | `tests/tools/test_supply_chain.py::test_runtime_never_installs_or_execs_fetched_code__SEC_305` | L2 `__import__("importlib").import_module(...)` back in `_base_parser` | the scan fails; my static-import test passes, so this clause is the scan's (its string check was removed as weak) |

### Error classes at the boundaries this task adds

| Boundary | Error | Class | Test |
|---|---|---|---|
| Loading an extra's entry point | `ImportError` (a missing extra package or dependency) | skip that extra, warning (MST-102) | P7 above |
| same | the loaded object is not a `ParserExtra` | skip, warning | P9 |
| same | any other exception | propagates (a defect) | P8 |
| A pin naming no installed parser | — | the unpinned choice, warning | P6 |
| No parser for a format, or an unknown format id | — | `ING_UNSUPPORTED_FORMAT` | P1, P2 |
| `assemble` on supplied text | missing, out-of-range or mismatched offsets; `\r` | `ValueError`, for Task 27's per-document boundary (`ING_DOCUMENT_FAILED`) | A5 to A7 |
| `from_json` on a child's answer | any wrong shape | `ValueError`, for Task 16's pool (`ING_PARSE_FAILED`) | B3 to B5 |

## Changed existing tests: planted faults

Each fault ran against the changed test in a scratch worktree with this task's files, and against
the old test taken from git on an untouched worktree of HEAD (same command form). Both
worktrees were removed afterwards.

| Test | Change | Fault | New test | Old test (git) |
|---|---|---|---|---|
| `tests/config/test_registry.py::test_registry_matches_spec_12__CFG_905` | A spec is read from `reg.keys()` by its key text, not `lookup`: a pattern key's text does not parse as a key | X1 `data.sqlite.synchronous` default `"FULL"` | fails | fails |
| `tests/config/test_registry.py::test_placeholders_of_later_milestones_are_refused` | `<format_id>` is now checked, so its clause moved: refusing a non-format-id is in the CFG-043 test; the tuple now holds `<corpus_id>` and an unknown placeholder | X2 `corpus_id` accepted; X3 the unknown-placeholder check removed | both fail | both fail |
| `tests/config/test_keys_ingest.py::test_key_specs_are_well_formed__CFG_100` | A pattern key is looked up through `ingest.parsers.text` | X4 an owner not starting `spec `; X6 the format-id check returns `False` (new test only) | both fail | X4 fails |
| `tests/config/test_keys_ingest.py::test_ingest_keys_match_spec_12_table__CFG_060` | The expected set includes the key (`P2_INGEST_KEYS`, `DERIVED_ROWS`) | X5 `ingest.retries` default 3; C3, C4 above | fails | X5 fails |

The old placeholder test's clause "`<format_id>` is refused" is meant to stop holding: T9-1
makes the placeholder valid. Its replacement is the refusal half of
`test_parser_pin_keys_accept_each_format_id__CFG_043__CFG_104` (C1, C2).

## Commands run (Python 3.13.18 unless stated)

| Command | Result |
|---|---|
| `uv run ruff check` | All checks passed |
| `uv run ruff format --check` | 314 files already formatted |
| `uv run pytest --suite pipeline --suite config -q` | 780 passed (before the static-loader test was added); 781 passed on 3.12 after it |
| `uv run pytest -n 0 tests/test_milestone_scope.py tests/config/test_keys_m1.py tests/config/test_userfile.py -q` (users of `P2_INGEST_KEYS`) | 22 passed |
| `uv run pytest -q` (full parallel run) | First 2,701 passed and 1 failed: the SEC-305 scan on my `importlib.import_module` (Deviations 2). After the fix, **2,703 passed** in 75 s |
| `uv run pytest --serial -q` | 9 passed |
| `uv run --isolated --python 3.12 pytest --suite pipeline --suite config -q` | 781 passed. The 3.12 interpreter was already present; nothing was downloaded |
| `uv run pytest tests/docs/test_publishable.py -n 0` (after this report was written) | 167 passed |

Other agents work in this tree (Task 6, FB-U2 round 5). The full run included their files as they
stood; it passed.

## Deviations and assumptions

1. **A file outside the dispatch's list: `tests/config/test_registry.py`.** Two of its tests
   assumed no `<format_id>` key existed. `test_placeholders_of_later_milestones_are_refused`
   expected a `<format_id>` pattern to be refused (CFG-043: "The `<corpus_id>` and
   `<format_id>` checks apply from M1"). `test_registry_matches_spec_12__CFG_905` looked up each
   registered key by its own text, which fails for the first pattern key. The edits are minimal
   and their faults are recorded above.
2. **A static import of parser modules, not `importlib.import_module`.** Choice 7 says the
   parser module is "imported lazily". The SEC-305 scan of `tests/tools/test_supply_chain.py`
   allows `import_module` only under `engine/`, and its planted forms show that is on purpose. So
   `_load_module` imports each module the table names with `from . import <name>`, one `case`
   per module (14), and `find_spec` still checks a module is installed before it is imported.
   Later parser tasks add only their module. **Task 16's parse child must reach parsers through
   `parser_for` or `choose_parser`**, not by importing a module by name.
3. **Interface additions, all with defaults.** `Block` gains `figure`, `ocr_confidence` (spec 03
   section 8.2 names both) and `line_start`, `line_end` (`Assembled` must carry line ranges, and
   the plan's `Block` had no field for them). The plan's `Block` and `ParseResult` fields have
   defaults, so parsers name only what they provide. `Assembled.line_count` and
   `assemble.line_count` are added (DAT-104's rule; the test checks it against
   `storage.chunks.line_count_of`). `choose_parser` returns the parser with its warnings, and
   `parser_for` is its `.parser` (MST-102: "says so in `notices`"; there is no notice code for
   it, and `ingest/codes.py` is Task 9's, so the warnings are text, like `ParseResult.warnings`).
4. **The block offsets must hold the block's text.** When a parser supplies `text`, the
   assembler requires `text[char_start:char_end] == block.text` and raises `ValueError`
   otherwise (DAT-100 test: "`text[s:e]` equals each block's text"; DAT-112: the quote equals
   the slice). Spec 03 section 8.2 says a table block's text is "its rows serialized (9.2)", and
   ING-141 says "CSV keeps its own text". A Markdown pipe table's block must therefore carry the
   file's lines as its text. **Task 20 should know this.**
5. **Lines at the edges.** A zero-width block after a final `\n` names the last line, never
   `line_count + 1`. The blocks of the empty text have `line_start` and `line_end` null (DAT-104:
   the empty text has `line_count` 0, "the highest line number a locator can name"). An empty
   block in an assembled text takes the zero-width range where it came, and no separator is
   added for it.
6. **Capabilities per format.** They are read from spec 01 section 7.2 and spec 03 section 8.3.
   `has_headings` is given to `json`, `yaml` and `xml` because section 8.3 says "key as
   `heading_path`", although the 7.2 table shows `-` there. `eml` and `msg` declare none.
   `has_char_offsets` marks the formats whose parser supplies the text (ING-111), plus `rtf`
   ("offsets only", 8.3). `has_tables` is set for `docx`, `pptx`, `xlsx`, `html`, `markdown` and
   `csv`, not for `pdf` (ING-146). Only `has_tables` changes a fingerprint (spec 03 section 4,
   `options` table).
7. **`image`.** The row names the module `retrellysrag.ingest.parsers.image`, which does not
   exist in M1, with `extra = "ocr"`. The format is therefore absent from `registry()` (ING-153:
   image files are skipped `needs_ocr_extra`; that skip is Task 14's).
8. **Sniff rules** are named tokens: `magic` (`puremagic`), `zip_members` and `text`. The
   format table's docstring states what each means, and Task 14's `ingest/sniff.py` interprets
   them.
9. **Extras.** The entry-point group is `retrellysrag.parsers` (the spec names none). An entry
   point loads a `ParserExtra` (name, formats, the boolean switch key, factory). A pin wins over
   the switches either way (ING-102 states the two rules separately; a pin is explicit).
   Several extras whose switches are on are tried in name order.
10. **The ING-101 scan.** The plan's list of libraries includes `charset_normalizer`,
    `puremagic`, `py3langid` and `dateparser`, but each of those is used outside `parsers/` by
    plan design: `ingest/decode.py` (this task), `ingest/sniff.py` (Task 14) and
    `ingest/metadata.py` (Task 25; plan "Error boundaries", "Third-party calls in the parent").
    So the scan allows each of the four in its one wrapper module only (MST-041), and refuses
    them anywhere else. Its known limits are tested: a dynamic import is not seen, and a relative
    import is the project's own.
11. **Decoding.** When `charset-normalizer` finds no encoding, UTF-8 with counted replacement is
    used (ING-104 names no fallback). The guess for short or mixed bytes can be wrong; for
    example, French Latin-1 text came back as `cp1250` in a probe. The spec's order allows this.
    The tests use German Latin-1 text, which is read correctly. The count is of replaced
    sequences (Python's `replace` rule), reported by the text parser as the warning
    `decode_replaced=<n>`.
12. **`ParseOptions` and `IngestSettings`.** `IngestSettings.from_view` reads every registered
    `ingest.*` key that is not a pattern, plus one pin per format id. `parse_options()` passes
    only the keys a parser reads (`PARSE_KEY_PREFIXES`: special toggles, tables, pdf, ocr,
    notebook, layout, the archive limits). The secret and injection settings never reach a child.
    A key not registered yet is absent, and its reader supplies the default (Task 37's rule for
    `options`).
13. **A parser module's convention.** A parser module imports its third-party library inside
    `parse`, not at module level: the parent imports the module to read `name` and `version`
    (stated in `parsers/__init__.py`). No test enforces it yet. Tasks 17 to 22 should follow it,
    or the coordinator should rule otherwise.
14. **ING-105 fixtures.** `FIXTURES` in `test_registry.py` holds text fixtures only (paragraphs,
    Latin-1, UTF-16, undecodable). Each later parser task, or Task 34, should add its formats'
    fixtures. The test fails if a fixture names a format with no parser.

## CH rows proposed

None: no plan, spec or kickoff text was changed.

## Not completed

Nothing in the task's scope is left. The `[CAL]` and spec points are recorded under Deviations.
