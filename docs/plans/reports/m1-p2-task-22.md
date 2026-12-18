# M1 P2 Task 22: Code parser and code chunking

Plan: `docs/plans/2026-12-10-m1-p2-ingestion.md`, Task 22 (wave 6, review unit U18). Not committed.

## Files

| File | State |
|---|---|
| `src/retrellysrag/ingest/parsers/code.py` | new: the `code:<language>` parser (parse child) |
| `src/retrellysrag/ingest/codechunk.py` | new: the code block contract, `chunk_code` and its helpers (parent) |
| `tests/ingest/parsers/test_code.py` | new: 26 tests (9 functions) |
| `tests/ingest/test_codechunk.py` | new: 34 tests (14 functions) |

No other file was touched. `parsers/__init__.py` already had `case "code"` in `_load_module`, and
the format table already listed the 15 `code:<language>` entries.

## Requirements now covered by passing tests

| ID | Tests |
|---|---|
| ING-113 | `parsers/test_code.py::test_code_byte_offsets_survive_bom_and_crlf__ING_113` (UTF-8 with BOM and `\r\n`, Latin-1, UTF-16 LE with BOM, mixed `\r\n`/`\r`/`\n`); `::test_byte_offsets_withheld_when_the_bytes_do_not_round_trip__ING_113` |
| ING-240 | `test_codechunk.py::test_definitions_fitting_maximum_never_split__ING_240` (15 grammars); `::test_members_of_a_split_body_stay_whole__ING_240` (5 languages); `parsers/test_code.py::test_comments_decorators_and_prelude_belong_to_their_unit__ING_240` |
| ING-241 | `test_codechunk.py::test_split_definition_pieces_carry_signature_header__ING_241`; `::test_brace_signature_runs_through_the_opening_of_the_body__ING_241` |
| ING-242, DAT-103 | `test_codechunk.py::test_code_chunk_fields_and_ranges__ING_242__DAT_103` (3 encodings); `::test_chunk_code_needs_the_version_index__ING_242`; `parsers/test_code.py::test_each_bundled_grammar_parses_into_units__ING_242` (15) |
| ING-243 | `test_codechunk.py::test_fallback_for_error_heavy_and_unknown__ING_243`; `::test_fallback_merges_a_small_tail__ING_243`; `::test_code_block_without_a_tree_is_one_chunk_when_it_fits__ING_243`; `parsers/test_code.py::test_unparsable_code_falls_back__ING_243`; `::test_unknown_language_is_parsed_without_a_grammar__ING_243`; `::test_deep_nesting_parses_without_failure__ING_243` |
| ING-244 | `test_codechunk.py::test_code_heading_path_empty__ING_244` |
| ING-245 | `test_codechunk.py::test_minified_file_skipped_generated__ING_245` (the parser's verdict and `skip_reason`; recording the skip is Task 27/29's, see deviation 3) |
| ING-246 | `test_codechunk.py::test_missing_grammar_falls_back_with_notice__ING_246` (socket guard); `::test_notice_only_for_missing_grammars__ING_246`; `parsers/test_code.py::test_fixture_table_covers_every_bundled_grammar__ING_246`; `::test_grammars_load_in_the_real_pool_child__ING_246` (`slow`: a real parse child, `python -I`, every grammar) |
| ING-202 (also) | `test_codechunk.py::test_statement_over_maximum_split_at_line_boundaries__ING_202` (section 12 step 6) |

Every name in the plan's requirement map for Task 22 exists with that name.

## Items handed over at dispatch

| Item (kickoff, plan) | How it was met | Test |
|---|---|---|
| Tasks 22, 23, 24 and 27 build one `PlacementIndex` per version, in the source encoding for code, and call `placement_for(index, ...)` | `chunk_code(..., index=...)` takes the version's index and places every chunk with `placement_for`. `source_encoding(blocks)` gives the codec the caller builds the index with: the file block's `native.encoding`, else UTF-8 | `test_code_chunk_fields_and_ranges__ING_242__DAT_103` builds `PlacementIndex(assembled, encoding=source_encoding(...))` and checks the bytes of every chunk |
| Parser modules load by static import | `_load_module` already had `case "code"`. The grammars load by a static `match`, one `import tree_sitter_<x>` per language (SEC-305) | `test_grammars_load_in_the_real_pool_child__ING_246` |
| A parser imports its third-party library inside `parse` | `tree_sitter` and the grammar are imported inside `CodeParser.parse`. `codechunk.py` imports neither | the ING-101 AST scan of Task 15 passes in the `pipeline` run |
| Parsing runs only in the parse pool's child | `chunk_code` reads blocks only and never parses | the real-pool test |
| The assembler refuses block offsets that do not slice to the block's text | every unit block's offsets hold its text; each test assembles the result | `test_each_bundled_grammar_parses_into_units__ING_242` calls `assemble` for each grammar |
| U18 focus: code units and byte offsets in the original encoding | see "Design" and deviations 5, 6 and 18 | ING-113 and ING-242 tests above |
| A missing grammar falls back with a notice; no download | `ImportError` gives the fallback and the warning `grammar_missing=<language>`; `grammar_notice_message(language)` names the language and `[codepack]` | `test_missing_grammar_falls_back_with_notice__ING_246` patches `socket.create_connection`, `socket.getaddrinfo`, `socket.socket.connect` and `connect_ex`; none is called |

## Design (for Task 24, Task 27 and the reviewer)

The parser (`code.py`, run in the child) returns `text`: the decoded file with `\r\n` and `\r` as
`\n` (ING-111). Its blocks are:

* **The file block.** Kind `code`, the whole text, byte range `[BOM length, file length]`,
  `code_language`. Its `native` holds `language`, `encoding`, `units` (the count of unit blocks),
  `error_fraction`, `grammar` (`ok`, `missing`, or None when not tried) and `generated`.
* **The unit blocks.** Nested in the file block, in document order, each parent before its
  children (pre-order). One per syntax-tree unit: at the root a `prelude` (the statements before
  the first definition), each `definition` and each other `statement`; inside each definition,
  its body's members, recursively, to `MAX_NESTING` = 32 `[CAL]`. Each carries `symbol_path` (a
  statement takes its definition's path), an exact byte range, and `native`: `language`, `unit`
  and, for a definition, `signature` (a character range).

The chunker (`codechunk.py`, run in the parent):

* `nested_unit(block)` tells the unit blocks apart. Task 24's structure chunker must take the
  file block as the one code unit of section 11 step 3 and pass it to `chunk_code`, skipping
  blocks for which `nested_unit` is true.
* `chunk_code` finds the unit blocks in the index, checks that their count equals
  `native.units`, rebuilds the tree, and packs as section 12 says.
* Placement comes from `placement_for`: lines, the symbol path of the innermost unit block that
  holds the chunk, and bytes that are exact at unit edges and mapped inside a unit in the source
  encoding.
* The chunk's `native` is replaced by `{"language": ...}` (ING-242).

Public names Task 24 and Task 27 use: `chunk_code`, `nested_unit`, `source_encoding`,
`skip_reason`, `missing_grammars`, `grammar_notice_message`, `grammar_warning`,
`GENERATED_LINE_CHARS`, `SKIP_GENERATED`, `GRAMMAR_EXTRA`. From `parsers/code.py`:
`BUNDLED_LANGUAGES`, `MAX_NESTING`, `CodeParser`, `create_parser`.

## Red runs (test first)

**Red run 1**, before any code, `uv run pytest -n 0 tests/ingest/parsers/test_code.py
tests/ingest/test_codechunk.py -q`:

```
E   ModuleNotFoundError: No module named 'retrellysrag.ingest.codechunk'
ERROR tests/ingest/parsers/test_code.py
ERROR tests/ingest/test_codechunk.py
!!!!!!!!!!!!!!!!!!! Interrupted: 2 errors during collection !!!!!!!!!!!!!!!!!!!!
```

**Red run 2**, against a stub of the new API, to show the behaviour red and not only a missing
module. The stub parser returned one file block with no units and no byte range; the stub
`chunk_code` returned the whole block as one chunk. Same command plus `-p no:randomly`:
`52 failed, 2 passed in 0.29s`. Examples of the assertion failures:

```
FAILED tests/ingest/parsers/test_code.py::test_code_byte_offsets_survive_bom_and_crlf__ING_113[utf8_bom_crlf]
E       assert (None, None) == (3, 168)
FAILED tests/ingest/test_codechunk.py::test_definitions_fitting_maximum_never_split__ING_240[python]
FAILED tests/ingest/test_codechunk.py::test_minified_file_skipped_generated__ING_245
E       assert None == 'generated'
FAILED tests/ingest/parsers/test_code.py::test_deep_nesting_parses_without_failure__ING_243
E       assert 0 == 32
FAILED tests/ingest/test_codechunk.py::test_chunk_code_needs_the_version_index__ING_242
E       Failed: DID NOT RAISE <class 'ValueError'>
FAILED tests/ingest/parsers/test_code.py::test_unparsable_code_falls_back__ING_243
E       assert 0.0 > 0.3
```

The two tests that passed against the stub are
`test_fixture_table_covers_every_bundled_grammar__ING_246` and
`test_notice_only_for_missing_grammars__ING_246`. Each is shown to fail on its own planted fault
(M32 and M31 below).

Ten red failures came from the fixtures, not from the code. In the brace languages,
a + b + big came to 55 or 57 words against the test's maximum of 50. I raised that test's
maximum to 60; every invariant it states still holds, and it asserts them. The `test_*` names
did not change.

## Guards and branches, with the fault each test fails on

| Guard or branch (failure it prevents) | Test | Mutant (killed) |
|---|---|---|
| Merge only while the span is at most the target (a definition above the target merging with small siblings) | `test_definitions_fitting_maximum_never_split__ING_240` | M1 |
| A unit above the maximum is split (oversize chunks) | the same, `[csharp]` | M2 |
| The first member takes the split unit's start (the signature in the first piece) | `test_split_definition_pieces_carry_signature_header__ING_241` | M3 |
| The last member takes the unit's end (the closing brace lost) | `test_brace_signature_runs_through_the_opening_of_the_body__ING_241` | M4 |
| A header holds only the signatures not in the text | ING-241 test | M5 |
| Only an error share above the setting falls back | `test_fallback_for_error_heavy_and_unknown__ING_243` | M6 |
| `symbol_path` null in the fallback | the same | M7 |
| The index must hold every unit block (silent loss of structure) | `test_chunk_code_needs_the_version_index__ING_242` | M8 |
| A generated file is refused, never chunked | `test_minified_file_skipped_generated__ING_245` | M9 |
| A code block with no tree is one chunk when it fits | `test_code_block_without_a_tree_is_one_chunk_when_it_fits__ING_243` | M10 |
| The fallback packs runs of non-blank lines | ING-243 fallback test | M11 |
| Generated means over 10,000, counted in characters | ING-245 test | M12, M13 |
| An `ImportError` of a grammar means the grammar is missing (a crash) | `test_missing_grammar_falls_back_with_notice__ING_246` | M14 |
| A codec is used only when it round-trips (wrong offsets for a file with U+FFFD) | `test_byte_offsets_withheld_when_the_bytes_do_not_round_trip__ING_113` | M15 |
| `\r\n` counted as two bytes; the BOM counted | ING-113 test | M16, M17 |
| Leads attach only when adjacent and starting their own line | `test_comments_decorators_and_prelude_belong_to_their_unit__ING_240` | M18, M19 |
| Tokens after a member join it; a body's closing delimiter does not | `test_each_bundled_grammar_parses_into_units__ING_242` (`[c]`, `[cpp]`) | M20, M21 |
| Nesting bound (recursion on a hostile file) | `test_deep_nesting_parses_without_failure__ING_243` | M23 |
| The prelude unit; its members as children | the grammar test, `[sql]` | M24, M30 |
| The error share is measured | `test_unparsable_code_falls_back__ING_243` | M25 |
| A decorated definition's signature starts at `def` | comments test | M26 |
| A body that wraps one list is unwrapped (Go `statement_list`) | `test_members_of_a_split_body_stay_whole__ING_240[go]` | M27 |
| Tree-sitter's UTF-8 bytes mapped to characters | ING-113 test | M28 |
| A Rust `impl` takes its type as its name | the grammar test, `[rust]` | M29 |
| Only `grammar_missing=` warnings give notices | `test_notice_only_for_missing_grammars__ING_246` | M31 |
| The fixture table equals the 15 bundled grammars | `test_fixture_table_covers_every_bundled_grammar__ING_246` | M32 |
| Every grammar loads in a real child | `test_grammars_load_in_the_real_pool_child__ING_246` | P1 |

## Planted faults

**Method for M1 to M32.** Run in a scratch worktree at HEAD
(`git worktree add --detach <scratch> HEAD`), with the four files copied in. One line of `src/`
was changed per row, then restored. Each row ran:

```
PYTHONDONTWRITEBYTECODE=1 PYTHONPATH=<scratch>/src:<scratch> .venv/bin/python -m pytest \
  -p no:randomly -p no:cacheprovider -n 0 -q -x -k "not real_pool" \
  tests/ingest/parsers/test_code.py tests/ingest/test_codechunk.py
```

The real-pool test is deselected in these rows: the child runs `python -I`, ignores PYTHONPATH and
loads the main tree. In the first pass that made M27 fail for the wrong reason; M27 was run again
with the deselection, as recorded below. The unmutated baseline in the worktree gave
`60 passed`. Both worktrees were removed with `git worktree remove --force`.

`CC` is `ingest/codechunk.py`; `CP` is `ingest/parsers/code.py`. Every row was killed; the result
column gives the first failing test and the run's own last line.

| Row | Fault (one line) | Result |
|---|---|---|
| M1 | CC: `joined ... <= target` to `<= maximum` | KILLED `test_definitions_fitting_maximum_never_split__ING_240[bash]`, 1 failed, 25 passed |
| M2 | CC: `if n > maximum:` to `if n > maximum * 100:` | KILLED `...ING_240[csharp]`, 1 failed, 28 passed |
| M3 | CC: `kids[0] = replace(kids[0], start=node.start)` to `kids[0] = kids[0]` | KILLED `test_split_definition_pieces_carry_signature_header__ING_241`, 1 failed, 41 passed |
| M4 | CC: `kids[-1] = replace(..., end=node.end)` to `kids[-1] = kids[-1]` | KILLED `test_brace_signature_runs_through_the_opening_of_the_body__ING_241`, 1 failed, 42 passed |
| M5 | CC: `a.signature[0] < span.start` to `<=` | KILLED `test_split_definition_pieces_carry_signature_header__ING_241`, 1 failed, 41 passed |
| M6 | CC: `fraction <= settings.max_error_fraction` to `<` | KILLED `test_fallback_for_error_heavy_and_unknown__ING_243`, 1 failed, 48 passed |
| M7 | CC: `symbol = placement.symbol_path if syntax else None` to `symbol = placement.symbol_path` | KILLED the same test, 1 failed, 48 passed |
| M8 | CC: the units-count check to `if False:` | KILLED `test_chunk_code_needs_the_version_index__ING_242`, 1 failed, 46 passed |
| M9 | CC: the generated refusal to `if False:` | KILLED `test_minified_file_skipped_generated__ING_245`, 1 failed, 51 passed |
| M10 | CC: the no-tree one-chunk branch to `if False:` | KILLED `test_code_block_without_a_tree_is_one_chunk_when_it_fits__ING_243`, 1 failed, 47 passed |
| M11 | CC: fallback `blank_lines=True` to `False` | KILLED `test_fallback_for_error_heavy_and_unknown__ING_243`, 1 failed, 48 passed |
| M12 | CP: `> GENERATED_LINE_CHARS` to `>=` | KILLED `test_minified_file_skipped_generated__ING_245`, 1 failed, 51 passed |
| M13 | CP: `len(line)` to `len(line.encode())` | KILLED the same, 1 failed, 51 passed |
| M14 | CP: `except ImportError:` to `except KeyError:` | KILLED `test_missing_grammar_falls_back_with_notice__ING_246`, 1 failed, 52 passed |
| M15 | CP: drop `and raw.encode(codec) == body` | KILLED `test_byte_offsets_withheld_when_the_bytes_do_not_round_trip__ING_113`, 1 failed, 4 passed |
| M16 | CP: `pos_raw = m.end()` to `pos_raw = m.start() + 1` | KILLED `test_code_byte_offsets_survive_bom_and_crlf__ING_113[utf8_bom_crlf]`, 1 failed |
| M17 | CP: `byte_start=bom,` to `byte_start=0,` | KILLED the same, 1 failed |
| M18 | CP: the lead adjacency loop to `while k > 0:` | KILLED `test_comments_decorators_and_prelude_belong_to_their_unit__ING_240`, 1 failed, 21 passed |
| M19 | CP: drop `and self._starts_line(member.start)` | KILLED the same, 1 failed, 21 passed |
| M20 | CP: token extension to `elif False:` | KILLED `test_each_bundled_grammar_parses_into_units__ING_242[c]`, 1 failed, 7 passed |
| M21 | CP: drop the closing-delimiter exception | KILLED `...ING_242[cpp]`, 1 failed, 8 passed |
| M23 | CP: drop `if depth < MAX_NESTING` | KILLED `test_deep_nesting_parses_without_failure__ING_243`, 1 failed, 22 passed |
| M24 | CP: `if first == 0: return units` to `if True:` | KILLED `...ING_242[sql]`, 1 failed, 18 passed |
| M25 | CP: `_error_fraction` returns 0.0 | KILLED `test_unparsable_code_falls_back__ING_243`, 1 failed, 23 passed |
| M26 | CP: decorated `sig_start` to `None` | KILLED the comments test, 1 failed, 21 passed |
| M27 | CP: the body unwrap to `if False:` | KILLED `test_members_of_a_split_body_stay_whole__ING_240[go]`, 1 failed, 54 passed |
| M28 | CP: `self._ascii = text.isascii()` to `True` | KILLED `...ING_113[utf8_bom_crlf]`, 1 failed |
| M29 | CP: `if node.type == "impl_item":` to `if False:` | KILLED `...ING_242[rust]`, 1 failed, 17 passed |
| M30 | CP: prelude children to `if False:` | KILLED `...ING_242[sql]`, 1 failed, 18 passed |
| M31 | CC: drop `if w.startswith(prefix)` in `missing_grammars` | KILLED `test_notice_only_for_missing_grammars__ING_246`, 1 failed, 53 passed |
| M32 | CP: drop `"kotlin"` from `BUNDLED_LANGUAGES` | KILLED `test_fixture_table_covers_every_bundled_grammar__ING_246`, 1 failed, 5 passed |
| P1 | CP: `import tree_sitter_go as g` to `import tree_sitter_gox as g`. Planted in the main tree (the child loads only the main tree), my own file, restored at once (`cmp` with a saved copy: identical) | `-k real_pool`: 1 failed, then 1 passed after restoring |

There is no M22. It was a guard that extended a member only over tokens that are not
whitespace-only. It survived its fault, and probes of every grammar (the fixtures plus bash
`case`/`;`, Go `var (...)`, Ruby, Kotlin, JavaScript without semicolons, PHP with HTML) found no
whitespace-only token. The guard was removed as unreachable, and every row was run again after
the removal. Before planting faults I also removed a redundant branch in `emit` (a unit above the
target closing the open chunk; the joined-span check already did this) and an unreachable
stateful-codec filter in `_source_codec` (see deviation 6).

## Commands and results (Python 3.13.18)

| Command | Result |
|---|---|
| `uv run ruff format` and `uv run ruff check` on the four files | `4 files left unchanged`; `All checks passed!` |
| `uv run pytest -n 0 -q -p no:randomly tests/ingest/parsers/test_code.py tests/ingest/test_codechunk.py --durations=5` | `60 passed in 0.66s`; slowest 0.18 s (the `slow` pool test) |
| `uv run pytest --suite pipeline -q` (parallel), with the task about half done | `1245 passed in 32.95s` |
| `uv run pytest --suite pipeline -q` (parallel), final | `18 failed, 1255 passed in 147.20s`. All 18 are in `tests/ingest/parsers/test_office.py`, which another agent was editing (uncommitted changes to it and to `tests/support/office_builder.py`). Not my files; not fixed, reported here |
| `uv run pytest --serial --suite pipeline -q` | `3 passed, 3519 deselected` |
| `uv run pytest tests/docs/test_publishable.py -n 0` | `167 passed` |

Other agents were working in the tree (the Task 20 parsers), so I ran my own suite only, as the
brief says. The full `uv run pytest` and the Python 3.12 run are the coordinator's, once per wave.

## Deviations and assumptions

1. **A file block plus nested unit blocks.** Plan Task 22: "the child returns one block per
   syntax-tree unit with its nesting, signature range and byte range". The Interfaces give
   `chunk_code(block: Block, text: str, ...)`, which takes one block. A code file therefore
   gives one file block (the code unit of section 11 step 3) and the unit blocks nested in it.
   `chunk_code` takes the file block and reads the units from the version's index. Task 35's
   tests already model nested code blocks (`test_code_placement_in_nested_blocks__ING_242`).
   **Task 24 must skip unit blocks** (`nested_unit(block)` true) when it forms code units.
2. **Keyword arguments added to `chunk_code`**, each with a default, as the plan allows:
   * `index`: the version's `PlacementIndex`, per the kickoff note.
   * `rel_path`: the first line of each index header. ING-244 and TIR-027 put "the relative
     path" in the header, and `chunk_code` has no other way to learn it. In M1 the caller
     passes the root-relative path; a repository-relative path needs work-tree origin, which
     is M7.
   * `section`: the chunking section of the block, for a code block inside a document.
3. **ING-245's skip reason.** `generated` is not a value of `SkipReason` (`ingest/sniff.py`, not
   my file), and the parse child has no skip channel. The parser flags the file block
   `generated` and warns `generated`. `skip_reason(result)` returns `"generated"`, and
   `chunk_code` refuses such a block with `ValueError`. **Task 27/29 must record the skip**, and
   `SkipReason` needs a `GENERATED` member. That is the same path the coordinator chose for
   `ING_FILE_ENCRYPTED` (kickoff, Task 17 row).
4. **ING-246's notice has no catalogue code.** The brief says to stop and report a needed code
   rather than edit `ingest/codes.py`. At this layer no code is needed: parsers report through
   `ParseResult.warnings`, as the PDF parser's `no_text_layer_pages=<n>` does. The parser warns
   `grammar_missing=<language>`; `missing_grammars(result)` and
   `grammar_notice_message(language)` give the language and the notice text, which names
   `[codepack]`. **Turning this into a `Notice` needs a catalogue code and a spec row**,
   alongside the missing-extra code of ING-132 the kickoff already gives to Task 27. That code
   is the coordinator's to add.
5. **A private import.** To find the codec, `code.py` calls `decode_module._guess_encoding`
   (`ingest/decode.py`, the one wrapper of charset-normalizer, MST-041). This happens only when
   neither a BOM nor UTF-8 matches. Every candidate codec is verified: it must decode the bytes
   to exactly the decoded text and encode that text back to exactly the bytes. A public
   `decode` variant that returns its codec would remove this import (`decode.py` is not mine).
6. **Byte ranges withheld when the bytes do not round-trip.** For example, a UTF-8 file whose
   stray byte became U+FFFD (ING-104). The unit blocks then get null byte ranges and the warning
   `byte_offsets_unavailable`; the file block's range stays exact. DAT-103 counts bytes of the
   original file, and spec 01 allows `byte_start`/`byte_end` to be null. I removed a filter for
   stateful codecs because it cannot be reached: a 7-bit stateful encoding is valid UTF-8, so
   ING-104 reads it as UTF-8, and a codec that writes its own BOM fails the round trip.
7. **For Task 15 (observation, not fixed).** `ingest.decode` reads a short Latin-1 French file
   as `mac_latin2` (and, with more text, as `cp1257`), so `è` decodes as `č`. My ING-242 test
   takes whatever codec the decoder chose, and its offsets are exact in that codec. ING-104's
   choice may be worth a look.
8. **A code block with no tree** (a fenced block or a notebook cell from another parser) is one
   chunk when it fits the maximum (section 11 step 9). Otherwise it takes the fallback. A code
   file with no grammar always takes the fallback (ING-243: "pack ... to the target").
9. **The index header is on every code chunk.** It holds the path, then the symbol, then each
   enclosing signature not already in the chunk's text (ING-244, TIR-027), not only on later
   pieces. ING-241's "every piece but the first gets ... the enclosing signatures" holds
   because the first piece holds its own signature in its text. A header is None when no line
   remains.
10. **Symbol path of a chunk** is that of the innermost unit block holding it, through
    `placement_for`. Merged top-level siblings, or a prelude, have none.
11. **A statement above the target and within the maximum stands alone**, like a definition.
    Step 5 merges siblings only while the total stays at or below the target.
12. **Signature** runs from the definition's start through the opening of its body, read as:
    up to the first member, trailing whitespace dropped. With no member, it is the first line.
    A decorated Python definition's signature starts at `def`. An `export` or `template`
    wrapper's starts at the wrapper. Java annotations inside `modifiers` stay in it.
13. **The first piece of a split definition may be small**, for example a class signature and
    its docstring when the first method is above the target. Section 12 does not merge it
    forward.
14. **Step 7 (small tails) is applied** in the fallback (ING-243 names steps 5 to 7) and in
    line splits (`drafts.pack`). It is not applied in syntax mode: section 12 does not name it
    there, and a merge into a definition above the target would break "never merge across a
    definition larger than the target".
15. **`MAX_NESTING = 32` `[CAL]`** bounds recursion. Deeper definitions become statements.
16. **The error share** is measured over the UTF-8 of the normalized text, the bytes tree-sitter
    parses, not over the original bytes.
17. **`ingest.code.max_error_fraction` is applied in the parent** through
    `ChunkSettings.max_error_fraction`. `ParseOptions` does not carry `ingest.code.*`
    (`formats.PARSE_KEY_PREFIXES`), so the parser reports the share and does not decide.
18. **A limit of `PlacementIndex._byte_of` (Task 35's)**: it maps inside a block only with one
    extra byte per `\r\n`, so a piece cut inside a unit of a UTF-16 file with `\r\n` gets no
    byte range. Unit edges stay exact. My UTF-16 fixtures use `\n`.
19. **Error classes at this boundary.** An `ImportError` of `tree_sitter` or a grammar means the
    grammar is missing: the fallback and the warning, not a failure. Every other exception
    propagates; the parse child answers `ING_PARSE_FAILED` and the document fails (Task 16's
    boundary). `chunk_code` raises `ValueError` only for a caller's bug (choice 15).

## CH rows

None proposed. No plan, spec or kickoff text was changed.

## Not done

* The `generated` skip recording and its `SkipReason` value (deviation 3).
* The catalogue code for ING-246's notice (deviation 4).
* The full-tree and Python 3.12 runs (coordinator's).
