# M1 P2 U6 review: block model, assembler, decoding, format table, parser registry, plain text

| | |
|---|---|
| Unit | U6 of `docs/plans/2026-12-10-m1-p2-ingestion.md`: Task 15 (commit 5414a86), with T9-1 (`ingest.parsers.<format_id>`) |
| Report | `docs/plans/reports/m1-p2-task-15.md` |
| Requirements | ING-100, ING-101, ING-102, ING-104, ING-105, ING-110, ING-111; DAT-100, DAT-101, DAT-104, DAT-124, DAT-126; CFG-043, CFG-104; MST-041, MST-102; SEC-305; D-112 |
| Result | 0 blocker, 2 major, 6 minor (2 of them unverified) |

The committed versions were reviewed. Probes ran on macOS with Python 3.13: three probe tests
under `tests/_review_u6/` (all passed, so each defect they state holds), one scratch worktree at
HEAD for planted faults, and one interpreter probe of `decode`. The probe directory and the
worktree were removed afterwards. The other agent's uncommitted files (`model/codes_shared.py`,
the injection rules and their tests) were not touched or read for this review.

## U6-F1: every installed parser extra is imported for every document, so a broken extra for another format, with its switch off, fails plain-text parsing

| Field | Content |
|---|---|
| ID | U6-F1 |
| Severity | major |
| Status | confirmed |
| Requirement | ING-102 (an extra "replaces the base parser for that format" only "when ... its corpus switch is on"); MST-102 ("A missing optional capability ... is never a crash. The operation degrades"); ING-103 (a parse failure fails that document) |
| Where | `src/retrellysrag/ingest/parsers/__init__.py:90-106` (`_extras_for` calls `ep.load()` on every entry point of the group, before it knows the formats or the switch); `:160` (`choose_parser` calls it first, for every format, even when a pin names the base parser); `:95` (only `ImportError` degrades) |
| Scenario | The layout extra is installed for `pdf`, and its import fails with an `OSError` (a native library that does not load, the usual form of a failed `torch` DLL load on Windows) or a `RuntimeError` at import. The corpus has `ingest.layout.enabled = false`. Every `choose_parser` call, for `text`, `markdown` or any other format, raises that error: each document of the corpus fails to parse (in Task 16's child it becomes `ING_PARSE_FAILED` for every file), although the extra is off and serves another format. A pin of the base parser (`ingest.parsers.text = "text"`) does not avoid it |
| Evidence | Probe `test_probe_switched_off_extra_for_other_format_breaks_text`: an entry point `docling` whose `load()` raises `OSError`, switch off, no pin: `choose_parser("text", ...)` raises `OSError`; with the pin `{"text": "text"}` it raises too. Passed (the defect holds) |
| Suggested fix | Load an extra only when it could be chosen: when the format's pin names something other than the base parser, or when some extra switch in the options is on (or read the formats and switch from entry-point metadata, such as the entry point's name, before `load()`). Keep the allow-list rule for errors, but scope it to the extra being chosen, so a defect in an unused extra cannot fail another format |

## U6-F2: the assembler rewrites `\r\n` in a block's text but leaves the region character ranges pointing into the old text

| Field | Content |
|---|---|
| ID | U6-F2 |
| Severity | major |
| Status | confirmed |
| Requirement | Spec 03 section 8.2, `regions`: "the character range of the block text each covers"; ING-110 ("All line breaks are `\n`"); DAT-125 (a quote has the regions the parser reported); ING-112 |
| Where | `src/retrellysrag/ingest/assemble.py:51-52` (`_normalize`), used at `:72` and `:80` (`replace(block, text=text, ...)` keeps `block.regions` unchanged); the region contract in `src/retrellysrag/ingest/blocks.py:9-11` and `:65-66` |
| Scenario | A parser with no supplied text returns a block whose text has `\r\n` line breaks and line boxes as regions. PDFium's text extraction gives `\r\n` between lines, so Task 17's PDF parser is the first likely case, and the assembler's normalization (tested by mutant A3) invites parsers to rely on it. Block text `ab\r\ncd`, region over `cd` (4 to 6). After `assemble` the text is `ab\ncd`, and the region's 4 to 6 now holds `d` and runs past the end. Every region after the first `\r\n` of a block is shifted by one character per earlier `\r\n`, so the boxes a citation draws (DAT-125) mark the wrong words |
| Evidence | Probe `test_probe_region_offsets_shift_after_crlf_normalization`: after `assemble`, `out.text[r.char_start:r.char_end] == "d"`. Passed (the defect holds) |
| Suggested fix | Either remap each region's `char_start`/`char_end` through the normalization (subtract one for each `\r\n` before the offset), or refuse a `\r` in the text of a block that has regions (`ValueError`, as for supplied text) and state that parsers normalize before computing region ranges. Add a test with a region after a `\r\n` |

## U6-F3: a UTF-8 file with one stray byte is decoded whole as another code page, with no replacement counted

| Field | Content |
|---|---|
| ID | U6-F3 |
| Severity | minor (the literal order of ING-104 is followed; the outcome defeats its counting) |
| Status | confirmed |
| Requirement | ING-104 ("the byte-order mark, then UTF-8, then `charset-normalizer`. Undecodable bytes become U+FFFD and are counted"); DAT-126 |
| Where | `src/retrellysrag/ingest/decode.py:69-73` (strict UTF-8, else `charset-normalizer`'s guess decides the whole file) |
| Scenario | A German UTF-8 text file (a log, notes) holding one corrupt byte. Strict UTF-8 fails, `charset-normalizer` guesses `cp1250`, and every non-ASCII character becomes two wrong ones (`Grüße` → `GrĂĽĂźe`). The replaced count is 0, so the text parser reports no warning. Keyword search for the document's non-ASCII words fails and every quote of them is wrong, with nothing in the run report |
| Evidence | Interpreter probe: `decode(g.encode() + b"\xff" + g.encode())` for a German sentence `g` gave guess `cp1250`, text starting `'GrĂĽĂźe aus MĂĽnchen! Die Stra'`, count **0** |
| Suggested fix | Bring the reading of ING-104 to the owner: either decode as UTF-8 with counted replacement when the bytes are UTF-8 except for a small fraction of invalid sequences (`[CAL]`), or keep the guess and report a `decode_guessed=<codec>` warning so the run report shows it. The report's Deviation 11 notes guesses can be wrong but not this case |

## U6-F4: the extra contract takes only a boolean switch, so the OCR extra, the one extra the format table names, can never be switched on

| Field | Content |
|---|---|
| ID | U6-F4 |
| Severity | minor (no extra exists in M1; the entry-point contract is public and later changes break extras) |
| Status | confirmed |
| Requirement | ING-102; ING-152 (OCR runs "when `ocr` is `auto` or `force` and the extra is installed"); ING-153; the format table's `image` row (`extra = "ocr"`) |
| Where | `src/retrellysrag/ingest/parsers/__init__.py:71` (`switch: str  # a boolean corpus setting`) and `:174` (`if options.get(extra.switch) is True`); `src/retrellysrag/config/keys_ingest.py:245` (`ingest.special.ocr` is an enum `auto`, `off`, `force`, default `auto`) |
| Scenario | The OCR extra registers a `ParserExtra` for `image` with switch `ingest.special.ocr`. Its value is `"auto"` by default, which is not `True`, so `choose_parser("image", ...)` raises `ING_UNSUPPORTED_FORMAT` with the extra installed. Without a pin there is no way to route images to the extra |
| Evidence | Reading of `:174` against the registered key type; the value `"auto"` never passes `is True` |
| Suggested fix | Let a `ParserExtra` give a predicate over the options (or a switch key with the set of values that turn it on), and test it with an enum switch |

## U6-F5: four guards survive their own removal (D-112), one of which would crash with a real configuration snapshot

| Field | Content |
|---|---|
| ID | U6-F5 |
| Severity | minor |
| Status | confirmed |
| Requirement | D-112 (a test that passes with its requirement broken does not count); `.claude/rules/testing.md` ("Every guard ... has a test that fails when that guard alone is removed"); ING-102, ING-105, ING-110 |
| Where | (a) `src/retrellysrag/ingest/formats.py:218` (`or "<" in spec.key` in `IngestSettings.from_view`); (b) `src/retrellysrag/ingest/parsers/__init__.py:106` (extras sorted by name; the report's Deviation 9 states "tried in name order"); (c) `src/retrellysrag/ingest/assemble.py:61` (`prev.table_id is not None`); (d) `src/retrellysrag/ingest/blocks.py:198` (capabilities sorted in `to_json`) |
| Scenario | (a) Without the guard, `from_view` asks the snapshot for the pattern key itself; a real `ConfigSnapshot` raises `RagError` there, so Task 27's settings read fails for every corpus, while the only test uses a hand-made `View` whose `get` returns `None`. (b) With two extras for one format and both switches on, the choice follows entry-point iteration order (distribution directory listing), not the name; no test has two extras for one format. (c) Two table blocks with no `table_id` are joined by `\n` as rows of one table. (d) The wire form's capability order follows the hash seed; no fixture has two capabilities, so ING-105's two-seed test cannot see it |
| Evidence | Scratch worktree at HEAD, `PYTHONPATH=<worktree>/src:<worktree> <venv python> -m pytest -n 0 -p no:cacheprovider -q -x tests/ingest [tests/config/test_keys_ingest.py]`, one fault at a time: (a) guard removed: **274 passed**; (b) `return found[::-1]`: **255 passed**; (c) the `table_id is not None` line removed: **255 passed**; (d) `for name in value`: **255 passed**. Probe `test_probe_from_view_with_real_snapshot`: `from_view` on a real snapshot gives the pins, and `snap.get("ingest.parsers.<format_id>")` raises `RagError` |
| Suggested fix | Test `from_view` with a real snapshot (as `test_parser_pin_keys_accept_each_format_id__CFG_043__CFG_104` already builds one); add two extras for one format registered in reverse name order; add two `table_id`-less table blocks; give one determinism fixture two capabilities, or assert `to_json`'s capability list is sorted |

## U6-F6: `has_tables` is missing for the formats whose parsers route through the HTML or Markdown parser

| Field | Content |
|---|---|
| ID | U6-F6 |
| Severity | minor |
| Status | unverified |
| Requirement | ING-100 (capabilities); spec 03 section 4, the `options` table: `ingest.tables.wide_columns` and `.summary_rows` apply to "formats whose parser has the `has_tables` capability"; spec 03 section 8.3 (EPUB "through the HTML parser"; email "HTML body through the HTML parser"; Jupyter "Markdown cells through the Markdown parser"); spec 01 section 7.2 (EPUB, Email, Jupyter: table id `-`) |
| Where | `src/retrellysrag/ingest/formats.py:121-125` (`epub`, `eml`, `msg`, `ipynb` without `has_tables`) |
| Scenario | If Task 19's EPUB adapter keeps the HTML parser's table blocks (plan line 1553: "through the HTML parser"), an EPUB with a 14-column table is serialized by ING-141 with `wide_columns`. Changing `ingest.tables.wide_columns` from 12 to 20 changes that text and summary, but the processing fingerprint of EPUB versions leaves the key out, so they never become `stale_processing`. The same holds for an email's HTML body and a notebook's Markdown tables (their summaries) |
| Evidence | Reading of the format table against section 8.3 and section 4. Spec 01 section 7.2 marks these formats `-` for table ids, which disagrees with routing them through parsers that give tables, so the expected behaviour is not settled |
| Suggested fix | Settle whether EPUB, email and notebook results carry table blocks (spec 01 section 7.2 against spec 03 section 8.3). If they do, give those rows `has_tables`; if not, Tasks 19 and 21 must turn the delegated parser's tables into paragraphs, with a test |

## U6-F7: the ING-105 test's child processes are not stopped tree and all

| Field | Content |
|---|---|
| ID | U6-F7 |
| Severity | minor |
| Status | confirmed |
| Requirement | `.claude/rules/testing.md` ("Every test that starts a process stops it in a `finally` or fixture, tree and all"; the Windows venv launcher trap) |
| Where | `tests/ingest/parsers/test_registry.py:594-603` (`subprocess.run(..., timeout=120)`) |
| Scenario | On Windows `sys.executable` in the venv is a launcher that starts the real interpreter as a child. If a parse hangs (for example a later fixture that sends `charset-normalizer` into a slow path), `subprocess.run` kills only the launcher at the timeout; the real interpreter keeps running on the CI runner |
| Evidence | Reading: `subprocess.run` calls `Popen.kill()` on the direct child only; the trap is listed in the rules' "Three systems" table |
| Suggested fix | Start the child with `Popen` and stop it with the tree helpers of `tests/support/procs.py` in a `finally` |

## U6-F8: the block model has no place for `heading_path_source`

| Field | Content |
|---|---|
| ID | U6-F8 |
| Severity | minor |
| Status | unverified |
| Requirement | ING-114 (6) and DAT-123 (`heading_path_source = heuristic`); spec 10 `Locator.heading_path_source`, a field beside `native` |
| Where | `src/retrellysrag/ingest/blocks.py:110-134` (`Block`); the plan's Interfaces `Block` (plan line 408) has none either |
| Scenario | Task 17's PDF parser must mark heuristic heading paths. With no field, it can only put the mark in `native`, and Task 24 must know to lift it into the placement's own `heading_path_source`. If the two tasks pick different keys, the mark is lost and DAT-123 fails silently |
| Evidence | Reading. Settled by Task 17's dispatch naming where the mark travels, or by a `heading_path_source` field on `Block` with its JSON shape check |
| Suggested fix | Add an optional `heading_path_source` field (null by default, values as spec 10's `Locator` uses them) to `Block` and `_BLOCK` now, before Tasks 17 and 24 start, or state the `native` key in both dispatches |

## Checked and found sound

- Offsets in code points: the assembler builds and checks offsets on Python `str` slices; astral characters tested in both modes (DAT-100). Supplied offsets out of range, reversed, missing or not holding the block's text are refused with `ValueError`.
- Lines: `line_of` counts `\n` before the offset, the last line from `end - 1`, clamped to `line_count`; zero-width blocks after a final `\n` name the last line; the empty text has no lines (DAT-101, DAT-104). `line_count` agrees with `storage.chunks.line_count_of` for the five cases.
- `\r\n` and `\r`: the text parser normalizes before splitting; supplied text with `\r` is refused; only `\n` breaks a line (`\v`, `\f`, U+2028, U+0085 tested).
- BOM: UTF-32 marks tried before UTF-16; the mark is dropped; a second U+FEFF is kept; counting is per call through a `ContextVar`; a U+FFFD in the file is not counted.
- The JSON round trip: every field, including nested regions, cells, figures and raw dates, survives `json.dumps`/`loads`; wrong shapes (booleans as integers, unknown fields, kinds, statuses and capabilities) are refused field by field.
- The format table against spec 03: all 32 format ids and every extension of ING-117 are read from the spec by `tests/support/spec_tables.py`, not copied; no extension belongs to two formats; `image` has no module in M1 and is absent from `registry()`.
- T9-1: `<format_id>` is case-sensitive and matches only format ids; `code`, `code:`, `code:cobol` and the placeholder itself are unknown; pin keys load from a config file with the quoted `code:python` segment; the lazy import has no cycle, and loading `default_registry()` imports no `retrellysrag.ingest` or `retrellysrag.storage` module (checked in a fresh interpreter); the first check costs about 0.04 s.
- SEC-305: `tests/tools/test_supply_chain.py` is unchanged by the commit; `_load_module` uses static relative imports only, and the static-import test matches the table's modules.
- ING-101 scan: the forms and limits it states are planted and tested; no parser library is imported outside `ingest/parsers/` and the four wrappers.
- Planted faults from the report re-run in the scratch worktree, each failing as recorded: A10 (`line_of(end)`), P8 (`except Exception`), C2 (`.lower()`), D3 (the guess consulted first), and three of my own: every separator `\n\n` (fails ING-110), `prev` reset after each block (fails ING-110), and the text parser's warnings drawn from a set (fails ING-105's two-seed test).
- Test cost: the only process test is marked `slow`; monkeypatched module state (`FORMATS`, `importlib.metadata.entry_points`) is restored by `monkeypatch`; no fixed names outside `tmp_path`.

## Audit

| Finding | Outcome | Reason |
|---|---|---|
| U6-F1 | Confirmed; fix now (FB-U6) | A broken extra must never stop the base parser (ING-102, MST-102) |
| U6-F2 | Confirmed; fix now (FB-U6) | Region offsets must follow the `\r\n` normalisation |
| U6-F3 | Settled by a spec clarification, ING-104 (CH-085); fix now (FB-U6) | Valid multi-byte UTF-8 sequences outnumbering invalid bytes keeps UTF-8; otherwise `charset-normalizer` |
| U6-F4 | Confirmed; fix now (FB-U6) | An enum switch is on for any value but `off` |
| U6-F5 | Confirmed; fix now (FB-U6) | D-112: each check gets a test that fails without it |
| U6-F6 | Placed: Task 19 (`epub`) and Task 21 (`eml`, `msg`, `ipynb`) set `has_tables` where their parser yields tables, and reconcile spec 01 section 7.2 with spec 03 section 8.3 | The formats' parsers decide whether they produce tables |
| U6-F7 | Confirmed; fix now (FB-U6) | Testing rules: stop the whole tree |
| U6-F8 | Fix now (FB-U6): `Block` carries `heading_path_source` | The block model is Task 15's; Tasks 17 and 24 use it |

## Audit of FB-U6

FB-U6 (report `docs/plans/reports/m1-p2-fb-u6.md`) fixes U6-F1 to F5, F7 and F8. Accepted: the entry-point contract (one entry point per format, named by its `format_id`; the descriptor loads before its switch is read; the library is imported only in `create`), stated in the registry's module docstring, since M1 ships no extra; the U+FFFD count of ING-104 counts every U+FFFD in the UTF-8 result, which is the row's wording. The `charset-normalizer` misreading of some cp1252 text is spec 03 open point 5 (CH-086), for the owner at P2's close.

## Re-review of FB-U6

Commit 8ddb587 (report `docs/plans/reports/m1-p2-fb-u6.md`), read against the findings above,
ING-102 and ING-104 (CH-085). Probes ran on macOS with Python 3.13 in a scratch worktree at HEAD,
removed afterwards; nothing in the main tree was changed but this section.

| Finding | Verdict |
|---|---|
| U6-F1 | Fixed. A base pin returns before any entry point is enumerated; only entry points named by the asked `format_id` are loaded; any `Exception` from `ep.load()` or `create` degrades with a warning, and the next extra by name or the base parser is tried; a failed pinned extra is not retried. One gap remains, U6-R1 below |
| U6-F2 | Fixed. `_normalize_block` subtracts one per `\r\n` whose `\n` lies before an offset; checked by hand for one `\r\n`, several, a lone `\r` (length kept), `\r\r\n`, and a region spanning breaks. An offset between `\r` and `\n` lands after the new `\n` (report Deviation 6); no parser produces one |
| U6-F3 | Fixed as ING-104 states it: strict UTF-8 first; else UTF-8 with replacement, kept when code points at or above U+0080 other than U+FFFD outnumber every U+FFFD of the result; a tie goes to `charset-normalizer`; no answer keeps the UTF-8 result; only replacements are counted. Tests cover the keep case, the tie, zero valid code points, held U+FFFD on both sides, and the no-answer case |
| U6-F4 | Fixed. `_switch_on` is true for `True` or any text but `off`; tested with `ingest.special.ocr` `auto`, `force`, `off` and non-text values |
| U6-F5 | Fixed. Each of the four checks now has a test; P9 to P12 recorded |
| U6-F7 | Fixed. The ING-105 test starts each child with `Popen` and calls `tests.support.procs.stop` in a `finally` |
| U6-F8 | Fixed. `Block.heading_path_source` (`heuristic` or null) is carried by `to_json` and checked by `from_json` |

Planted faults run here (one change to `src/` each; `PYTHONPATH=<worktree>/src:<worktree> <venv python> -m pytest -n 0 -p no:cacheprovider -q tests/ingest/test_assemble.py tests/ingest/test_decode.py tests/ingest/parsers/test_registry.py`; clean run 43 passed):

| Fault | Result |
|---|---|
| `assemble.py`: a region's `char_end` not moved (`char_end=r.char_end`) | 1 failed (`test_region_ranges_follow_line_break_normalization__ING_110__ING_112`) |
| `parsers/__init__.py`: the load handler narrowed to `except (ImportError, OSError)` | 2 failed (`test_extra_that_fails_to_load_degrades__...`, `test_only_extras_that_could_apply_are_loaded__...`) |
| `decode.py`: every code point counted as non-ASCII (`ch >= "\x00"`) | 4 failed (cp1252, tie, no-answer tests) |
| `_switch_on`: `value == "auto"` instead of `value != "off"` (`force` off) | 1 failed (`test_switch_is_on_for_true_or_an_enum_value_other_than_off__...`) |

### U6-R1: a malformed `entry_points.txt` in any installed distribution still fails every unpinned format

| Field | Content |
|---|---|
| ID | U6-R1 |
| Severity | minor |
| Status | confirmed |
| Requirement | MST-102 ("A missing optional capability ... is never a crash"); ING-102; U6-F1 |
| Where | `src/retrellysrag/ingest/parsers/__init__.py:107` (`importlib.metadata.entry_points(group=...)` is outside any handler) |
| Scenario | Some installed distribution, not an extra and in any group (here `console_scripts`), has a line without `=` in its `entry_points.txt`. `entry_points()` parses every distribution before filtering by group and raises `TypeError` (`Pair.__new__() missing 1 required positional argument`). `choose_parser` raises it for every format that is not pinned to its base parser, so every document fails to parse. The defect predates FB-U6, but it is the one remaining path by which installed-package metadata stops the base parser |
| Evidence | Interpreter probe in the scratch worktree with a fake `bad-1.0.dist-info` on the path: `choose_parser("text", ParseOptions(settings={}, pins={}))` raised `TypeError`; with the pin `{"text": "text"}` it returned the base parser |
| Suggested fix | Wrap the `entry_points(...)` call in `except Exception`, warn that the extras could not be listed, and go on with no extras; add a test that monkeypatches `importlib.metadata.entry_points` to raise |

Result of the re-review: 0 blocker, 0 major, 1 minor (U6-R1). Each of U6-F1 to F5, F7 and F8 is fixed.

## Audit of the re-review

| Finding | Outcome |
|---|---|
| U6-R1 | Fixed directly: `_extras_for` catches any error from `entry_points()`, warns and uses no extra; `test_unreadable_entry_point_metadata_degrades_to_the_base_parser__ING_102__MST_102` failed on the code before the fix (2 failed, `TypeError` and `OSError`) and passes after. U6 is closed |
