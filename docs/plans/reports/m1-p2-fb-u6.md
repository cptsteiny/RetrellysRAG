# M1 P2 FB-U6: fix batch for review unit U6 (Task 15, block model and parser registry)

Task: fixes U6-F1 to U6-F5, U6-F7 and U6-F8 of `docs/plans/reviews/m1-p2-u6-block-model.md`
(plan `docs/plans/2026-12-10-m1-p2-ingestion.md`, Task 15, commit 5414a86). U6-F6 is left alone
(placed in Tasks 19 and 21). U6-F3 follows ING-104 as made exact in commit a991f22 (CH-085) and
the coordinator's update. Not committed.

## Findings and how each was met

| Finding | Change | Tests |
|---|---|---|
| U6-F1 | `choose_parser` loads only the extras that could apply. A pin naming the base parser returns it before any entry point is loaded. Otherwise only the entry points named by the asked `format_id` are loaded (new convention, see Deviation 1); those of other formats never are. An extra's parser is built (`create`) only when it is pinned or its switch is on. Any `Exception` from `ep.load()` or from `create` degrades to the next choice (the next extra by name whose switch is on, else the base parser) with a warning naming the entry point (`ep.value`) or the extra; a pinned extra that fails is not tried again. `KeyboardInterrupt` and `SystemExit` propagate. | `test_extra_that_fails_to_load_degrades__ING_102__MST_102` (ImportError, OSError, RuntimeError at load for its own format; a non-extra entry point; degrade to the next extra; an interrupt propagates); `test_extra_whose_parser_fails_to_build_degrades__ING_102__MST_102` (OSError and RuntimeError in `create`, switched and pinned); `test_only_extras_that_could_apply_are_loaded__ING_102__MST_102` (OSError and RuntimeError at load for another format, switch off and on, with and without a base pin: never loaded, no warning; for its own format with the base pinned: not loaded); `test_entry_point_whose_extra_does_not_serve_its_format_is_skipped__ING_102` |
| U6-F2 | The assembler's `_normalize_block` turns `\r\n` and `\r` into `\n` and moves each region's `char_start` and `char_end` by one for every `\r\n` whose `\n` lies before the offset (a lone `\r` keeps its length). A region without a range keeps none. No other field of `Block` holds an offset into the block's text (`byte_start`/`byte_end` are file bytes; the block's own `char_start`/`char_end` are assigned by the assembler). Supplied text with `\r` is still refused, so only the build path needs the mapping. | `test_region_ranges_follow_line_break_normalization__ING_110__ING_112` (a region after one `\r\n`; five regions after several `\r\n` and a lone `\r`, in a second block; a region spanning line breaks) |
| U6-F3 | `decode`: bytes not wholly valid UTF-8 are decoded as UTF-8 with replacement (Python's `replace` rule, one U+FFFD per maximal invalid subpart, counted). The result is kept when its code points at or above U+0080, U+FFFD not counted, are more than its U+FFFD; otherwise, a tie included, `charset-normalizer` chooses; when it gives no answer the UTF-8 result is kept. | `test_utf8_with_a_stray_byte_stays_utf8_and_counts_it__ING_104` (`Grüße` plus one stray byte: UTF-8, 1 counted, detector not asked; the review's German probe; a truncated three-byte sequence is one U+FFFD; a held U+FFFD); `test_tie_or_fewer_valid_code_points_go_to_charset_normalizer__ING_104` (one valid non-ASCII character and one stray byte; zero valid and one invalid byte; held U+FFFD cases); `test_cp1252_text_is_read_by_charset_normalizer__ING_104`; `test_no_detector_answer_keeps_the_utf8_result__ING_104` (the wrapper monkeypatched to answer None) |
| U6-F4 | `_switch_on(value)`: on for the boolean `True` or a text value other than `off`; everything else (False, None, an integer, `off`, absent) is off. | `test_switch_is_on_for_true_or_an_enum_value_other_than_off__ING_102__ING_152` (`ingest.special.ocr` `auto` and `force` route `image` to the OCR extra; `off`, None, False, 1 and absent leave `image` unsupported; a boolean switch: True on, False, 1 and `off` off) |
| U6-F5 | Tests only; the four checks were right. | (a) `test_pins_from_a_real_configuration_snapshot__ING_102__CFG_043` (a `ConfigService` snapshot from a written config file); (b) `test_extras_for_one_format_are_tried_in_name_order__ING_102` (two extras listed in both orders); (c) `test_table_blocks_without_table_id_are_not_rows_of_one_table__ING_110`; (d) `test_capabilities_are_written_in_name_order__ING_105` (a `frozenset` subclass that iterates in reverse name order stands for an unlucky hash seed, so the fault is caught on every run, not one in 24) |
| U6-F7 | `test_same_bytes_same_result__ING_105` starts each child with `Popen` and calls `tests.support.procs.stop` in a `finally` around `communicate(timeout=120)`, so a hung child's whole tree is killed and reaped. | the same test (planted fault P23) |
| U6-F8 | `Block.heading_path_source: Literal["heuristic"] \| None = None` (`HeadingPathSource`, `HEADING_PATH_SOURCES` exported), carried by `to_json` and checked by `from_json` (`_opt(_one_of(...))`: null or `heuristic`; a missing field, `outline`, the empty text, an integer and a list are refused). | `test_block_carries_heading_path_source__DAT_123__ING_114`; the ING-101 round trip now sets it on its heading block |

## Files changed

- `src/retrellysrag/ingest/parsers/__init__.py` (U6-F1, U6-F4; module docstring states the entry-point contract)
- `src/retrellysrag/ingest/assemble.py` (U6-F2)
- `src/retrellysrag/ingest/decode.py` (U6-F3)
- `src/retrellysrag/ingest/blocks.py` (U6-F8; the region docstring says the assembler moves ranges)
- `tests/ingest/parsers/test_registry.py`, `tests/ingest/test_assemble.py`, `tests/ingest/test_decode.py`

No plan, spec or kickoff edited.

## Requirement IDs covered by passing tests

ING-102, MST-102 (extras: loading scope, any-exception degrade, switch rule, name order, pins);
ING-104 (CH-085 rule); ING-105 (capability order; determinism test stops its tree); ING-110,
ING-112 (region ranges after normalization; table blocks without `table_id`); ING-114 (6) and
DAT-123 (`heading_path_source` field); ING-152 (enum switch); CFG-043 (`from_view` on a real
snapshot).

## Red run (step 1)

Before any `src` change, `uv run pytest -n 0 -p no:cacheprovider -q tests/ingest/test_assemble.py tests/ingest/test_decode.py tests/ingest/parsers/test_registry.py`: `9 failed, 34 passed`.

| Test | Failure on HEAD `src` |
|---|---|
| `test_region_ranges_follow_line_break_normalization__ING_110__ING_112` | `assert ['ab', 'd'] == ['ab', 'cd']` |
| `test_utf8_with_a_stray_byte_stays_utf8_and_counts_it__ING_104` | `assert ('䝲쎼쎟旿', 0) == ('Grüße�', 1)` (the detector's guess) |
| `test_cp1252_text_is_read_by_charset_normalizer__ING_104` | first version, French text: `charset-normalizer` answered cp1250 (`crème` read `crčme`); see Assumption 4 |
| `test_block_carries_heading_path_source__DAT_123__ING_114` | `KeyError: 'heading_path_source'` (the wire form has no such field) |
| `test_extra_that_fails_to_load_degrades__ING_102__MST_102` | with the entry point named by the format, the old warning named `ep.name` (`'text'`), not the entry point's value: `assert False` on `any("broken_extra:EXTRA" in w ...)` |
| `test_extra_whose_parser_fails_to_build_degrades__ING_102__MST_102` | `OSError: no DLL` propagated from `create` |
| `test_only_extras_that_could_apply_are_loaded__ING_102__MST_102` | `OSError: [WinError 126] torch DLL` from the other format's entry point, asked for `text` |
| `test_entry_point_whose_extra_does_not_serve_its_format_is_skipped__ING_102` | `assert (0 == 1)`: the misregistered entry point passed silently |
| `test_switch_is_on_for_true_or_an_enum_value_other_than_off__ING_102__ING_152` | `RagError: ING_UNSUPPORTED_FORMAT` for `image` under `ocr = "auto"` |

Each failure is on behaviour, none on a new signature (the tests built `ParserExtra` and `Block` with
the old fields; `heading_path_source` was reached through `to_json`'s output). Tests that pass on
HEAD because HEAD was already right there (the U6-F5 tests, the tie and no-answer decode tests, the
Spanish cp1252 test) are shown by the planted faults below. Two assertions were added after the red
run: the no-retry case in `test_extra_whose_parser_fails_to_build_degrades` (P5) and the held-U+FFFD
tie in `test_tie_or_fewer_...` (P15, P16); each is shown by its planted fault.

## Guards and branches added

| Guard or branch (named failure) | Test | Mutant it fails on |
|---|---|---|
| `if ep.name != format_id: continue` (an extra of another format breaks this one, U6-F1) | `test_only_extras_that_could_apply_are_loaded` | P1 |
| `except Exception` at `ep.load()` (OSError, RuntimeError at import) | `test_extra_that_fails_to_load_degrades`, `test_only_extras_that_could_apply_are_loaded` | P2 |
| `except Exception` around `create` | `test_extra_whose_parser_fails_to_build_degrades` | P3 |
| base pin returns before any load | `test_only_extras_that_could_apply_are_loaded` | P4 |
| `failed` set: a failed pinned extra is not tried again | `test_extra_whose_parser_fails_to_build_degrades` | P5 |
| `format_id not in loaded.formats` (misregistration) | `test_entry_point_whose_extra_does_not_serve_its_format_is_skipped` | P6 |
| `isinstance(loaded, ParserExtra)` (kept clause of the old test) | `test_extra_that_fails_to_load_degrades` | B' below |
| `_switch_on` (enum switch, U6-F4) | `test_switch_is_on_for_true_or_an_enum_value_other_than_off` | P7, P8 |
| region range mapping (U6-F2) | `test_region_ranges_follow_line_break_normalization` | P13 |
| UTF-8 kept when non-ASCII outnumber U+FFFD (U6-F3) | `test_utf8_with_a_stray_byte_stays_utf8_and_counts_it`, `test_tie_or_fewer_...`, `test_cp1252_...` | P14, P15, P16, P18, P19 |
| no detector answer keeps the UTF-8 result | `test_no_detector_answer_keeps_the_utf8_result` | P17 |

## Planted faults

Scratch worktree at HEAD (`git worktree add --detach <scratch>/wt HEAD`) with the changed files
copied in; clean run there: `269 passed, 2 deselected` for `tests/ingest`. Each fault is one change
to `src/`, applied, run and reverted by a script; command each time:
`PYTHONPATH=<scratch>/wt/src:<scratch>/wt <repo>/.venv/bin/python -m pytest -n 0 -p no:cacheprovider -q <tests>`.

| # | Fault | Tests run | Result |
|---|---|---|---|
| P1 | `parsers/__init__.py`: the `ep.name != format_id` skip removed | `test_only_extras_that_could_apply_are_loaded__ING_102__MST_102` | 1 failed |
| P2 | load: `except Exception` -> `except ImportError` | `test_extra_that_fails_to_load_degrades__ING_102__MST_102`, `test_only_extras_that_could_apply_are_loaded__...` | 2 failed |
| P3 | `_build`: `except Exception` -> `except ImportError` | `test_extra_whose_parser_fails_to_build_degrades__ING_102__MST_102` | 1 failed |
| P4 | base-pin early return -> `if False:` | `test_only_extras_that_could_apply_are_loaded__...` | 1 failed |
| P5 | `extra.name in failed or` removed | `test_extra_whose_parser_fails_to_build_degrades__...` | 1 failed |
| P6 | ` or format_id not in loaded.formats` removed | `test_entry_point_whose_extra_does_not_serve_its_format_is_skipped__ING_102` | 1 failed |
| P7 | `_switch_on` -> `return value is True` | `test_switch_is_on_for_true_or_an_enum_value_other_than_off__ING_102__ING_152` | 1 failed |
| P8 | `_switch_on` -> `return bool(value)` | same | 1 failed |
| P9 | `return sorted(found, ...)` -> `return found` | `test_extras_for_one_format_are_tried_in_name_order__ING_102` | 1 failed |
| P10 | `formats.py`: ` or "<" in spec.key` removed | `test_pins_from_a_real_configuration_snapshot__ING_102__CFG_043` | 1 failed (`RagError: CFG_KEY_UNKNOWN ... ingest.parsers.<format_id>`) |
| P11 | `assemble.py`: `and prev.table_id is not None` removed | `test_table_blocks_without_table_id_are_not_rows_of_one_table__ING_110` | 1 failed |
| P12 | `blocks.py`: `sorted(value)` -> `value` in `to_json` | `test_capabilities_are_written_in_name_order__ING_105` | 1 failed |
| P13 | `assemble.py`: `if not block.regions:` -> `if True:` (no mapping) | `test_region_ranges_follow_line_break_normalization__ING_110__ING_112` | 1 failed |
| P14 | `decode.py`: `>` -> `>=` (a tie kept as UTF-8) | `test_tie_or_fewer_valid_code_points_go_to_charset_normalizer__ING_104` | 1 failed |
| P15 | `and ch != "�"` removed (a held U+FFFD counted as non-ASCII) | same | 1 failed |
| P16 | `text.count("�")` -> `replaced` | same | 1 failed |
| P17 | no-answer branch -> `guess = guess or 'cp1252'` | `test_no_detector_answer_keeps_the_utf8_result__ING_104`, `test_bytes_no_detector_reads_fall_back_to_counted_utf8__ING_104` | 2 failed |
| P18 | the keep-UTF-8 condition -> `if False:` | `test_utf8_with_a_stray_byte_stays_utf8_and_counts_it__ING_104` | 1 failed |
| P19 | the keep-UTF-8 condition -> `> ... >= 0` (always UTF-8) | `test_cp1252_text_is_read_by_charset_normalizer__ING_104` | 1 failed |
| P20 | `blocks.py`: `heading_path_source` check -> `_opt(_str)` | `test_block_carries_heading_path_source__DAT_123__ING_114` | 1 failed |
| P21 | `heading_path_source` check -> `_opt(_one_of(("outline",)))` | `test_parser_protocol_returns_only_own_types__ING_101` (changed test) | 1 failed |
| P22 | `pin = options.pins.get(format_id)` -> `pin = None` | `test_pinned_parser_and_entry_point_extra__ING_102` (changed: entry points renamed by format) | 1 failed |
| P23 | `parsers/text.py`: warnings -> `tuple({f"w{i}" for i in range(6)})` | `test_same_bytes_same_result__ING_105` (changed: `Popen` and `stop`) | 1 failed (`assert outputs[0] == outputs[1]`) |

Rewritten test: `test_extra_that_fails_to_load_degrades_and_others_propagate__ING_102` became
`test_extra_that_fails_to_load_degrades__ING_102__MST_102`. Its clauses: (1) an `ImportError`
degrades with a warning; (2) a non-`ParserExtra` entry point degrades with a warning; (3) any other
error propagates. Clause 3 is reversed by U6-F1 (any `Exception` degrades; P2 fails the new test).
Clauses 1 and 2, in a second scratch worktree at clean HEAD with the old test from git:

| Fault | Old test on HEAD | New test on the fix |
|---|---|---|
| A: the load handler catches `LookupError` instead (A' on the fix: `except Exception` -> `except LookupError`) | unchanged: 1 passed; with A: 1 failed | with A': 1 failed |
| B: the `isinstance(loaded, ParserExtra)` check removed (B' on the fix: the same check removed from the combined condition) | with B: 1 failed | with B': 1 failed |

Both scratch worktrees were removed (`git worktree remove --force`); `git worktree list` shows the
main tree only.

## Other paths of the changed code (step 6)

| Code | Callers | Covered by |
|---|---|---|
| `choose_parser`, `parser_for` | no `src` caller yet (Task 16's parse child will be one); `tests/ingest/parsers/test_text.py`, `test_registry.py` | the registry tests above; `test_text.py` (no extras installed: unchanged result) |
| `decode` | `ingest/parsers/text.py` | `test_decode.py`; `test_text.py`; ING-105 fixtures `text_latin1` (detector path, unchanged) and `text_undecodable` (BOM path, unchanged) |
| `assemble` / `_normalize_block` | no `src` caller yet; `test_registry.py` ING-105 | `test_assemble.py`; the move applies only to the build path, the supplied path still refuses `\r` (`test_supplied_text_offsets_are_kept_and_checked__ING_110`) |
| `Block` / `from_json` | parse child (Task 16, not yet landed) | round trip and shape tests in `test_registry.py` |

The fixes move no failure to another case that I can see: a broken extra for the asked format still
warns on every document of that format while unpinned (Deviation 1 says why), and a broken pinned
extra falls to the unpinned choice with two warnings.

## Commands run (Python 3.13.18, macOS)

| Command | Result |
|---|---|
| `uv run ruff check` | All checks passed (exit 0) |
| `uv run ruff format --check` | 314 files already formatted (exit 0) |
| `timeout 900 uv run pytest --suite pipeline` | 568 passed (exit 0) |
| `timeout 900 uv run pytest --suite config` | 227 passed (exit 0) |
| `timeout 1200 uv run pytest` | 2717 passed (exit 0) |
| `timeout 1200 uv run pytest --serial` | 9 passed, 2720 deselected (exit 0) |
| `uv run pytest tests/docs/test_publishable.py -n 0` (after this report was written) | 167 passed (exit 0) |

Not run: Python 3.12 (the coordinator's run).

## Deviations and assumptions

1. **Entry points are named by their `format_id` (U6-F1).** The brief asks that only extras for the
   asked format, with their switch on, be loaded. An entry point's format and switch are unknown
   before `ep.load()` unless the entry point says so, so the module docstring now sets the
   contract: one entry point per format served, named by that `format_id` (a multi-format extra
   registers several, which may load the same object). `ParserExtra.formats` stays, and an entry
   point whose extra does not list its name is skipped with a warning. The switch is read from the
   loaded `ParserExtra`, so for the asked format the light descriptor is loaded before the switch
   is known; the extra's heavy library is imported only in `create`, called only when the extra is
   pinned or switched on. A broken descriptor of the asked format therefore warns on each document
   of that format even with its switch off. ING-101 says only "Extras register through Python
   entry points"; no spec, plan or extra fixes the naming, and M1 ships no extra. Format ids with a
   colon (`code:python`) are legal entry-point names (the entry-point specification allows any
   character but `=`), though they need quoting in `pyproject.toml`.
2. **Warnings name the entry point by `ep.value`** (`module:attr`), since `ep.name` is now the
   format id and would not tell two broken extras apart.
3. **Switch rule (U6-F4):** "a bool `True`, or an enum value other than `off`" is read as any text
   value other than `off`; an integer, None, False or an absent key is off.
4. **ING-104 "its U+FFFD count"** is read as every U+FFFD of the UTF-8 result, one the file holds
   included (the spec's "its" refers to "that result"); the numerator leaves every U+FFFD out ("U+FFFD
   not counted"), and the returned count is the replacements only, as before ("a U+FFFD the file
   itself holds is text and is not counted"). `Grüße �` plus a stray byte is therefore a tie
   (2 against 2) and goes to `charset-normalizer`. Reading "its U+FFFD count" as the replacements
   only would flip that case; P16 separates the two readings.
5. **`charset-normalizer` misreads some cp1252 text.** For French and Portuguese cp1252 sentences
   (`Le café crème ...`, `A educação ...`) it answers cp1250 and reads `è` as `č`; for German it
   also answers cp1250 but the text happens to decode the same; a Spanish sentence is read as
   cp1252. ING-104 leaves the choice to `charset-normalizer`, so the cp1252 test uses the Spanish
   text and its docstring states the limit. This is not a defect of this batch, but the run report
   will show no sign of such a misreading (the count is 0); the coordinator may want an open point
   or a later `decode_guessed=<codec>` warning (the review's second option for U6-F3).
6. **Region offset between `\r` and `\n`:** an offset pointing between the two keeps the `\r`'s
   place (it lands just after the new `\n`); no parser should produce one, and no test pins it.
7. **`heading_path_source` values:** only `heuristic` is named (ING-114 (6), DAT-123; spec 10
   `Locator` lists the field without values), so the type is `Literal["heuristic"] | None`.

## CH rows proposed

None for this batch: no plan, spec or kickoff text was changed. If the coordinator wants the
entry-point naming contract (Deviation 1) written into spec 03 (ING-101) or the plan's Interfaces,
that edit and its CH row are the coordinator's to make.

## Not completed

Nothing in the brief is left open. U6-F6 is untouched as instructed.
