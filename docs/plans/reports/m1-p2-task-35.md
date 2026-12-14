# M1 P2 Task 35: chunk drafts, packing helpers and the sentence splitter

Plan: `docs/plans/2026-12-10-m1-p2-ingestion.md`, Task 35 (choice 8, Interfaces). Review unit
U14. Wave 4, run beside Tasks 16 and 33 in the shared tree. The first session stopped at a usage
limit before writing any file (checked with `git status`: none of the four files existed), and
the work was done again from the start.

## Handed-over items

The dispatch handed over no finding from an earlier review. Its review focus, and how it is met:

| Focus | How it is met | Test |
|---|---|---|
| Draft fields complete for the hand-off (Tasks 22, 23, 24, 27) | `ChunkDraft` plus `PlacementDraft` hold every column of `model.data.Chunk`, `ChunkPlacement` and `ChunkRegion` except what the hand-off computes (ids, `text_sha256`, `occurrence`, ordinal, links, chunker name and version, `indexed`, `chunk_seq`, `region_no`). `occurrences`, `links` and `native_of` compute the rest of step 10 from drafts alone | `test_draft_fields_complete__ING_200` compares the field sets with `model.data`'s records and builds a real `Chunk` and `ChunkPlacement` from two drafts through `model.ids.chunk_id` |
| `ChunkSettings` carries what ING-207 hashes | `target`, `maximum`, `minimum`, `overlap`, `splitter`, `max_error_fraction` (the code setting), and `wide_columns`; the tokenizer id comes from the `SizingTokenizer` | same test |
| Packing helpers | `pack` (steps 5 and 7), `split_oversize` (step 6, with overlap), `placement_for` (step 10's placement fields) | the tests below |
| Sentence splitter | `split_sentences` in `ingest/sentences.py` | `test_sentences.py` |
| No downloaded model | Tests count with a word-counting fake, a 20-tokens-per-character fake and `chars4` (`open_sizing_tokenizer("chars4", ...)`, which reads no file) | all |

## Files

Created: `src/retrellysrag/ingest/drafts.py`, `src/retrellysrag/ingest/sentences.py`,
`tests/ingest/test_drafts.py`, `tests/ingest/test_sentences.py`. No other file changed; no
`tests/support` builder was needed.

New types and names later tasks use (all in `ingest/drafts.py` unless named):
`ChunkSettings`, `PlacementDraft`, `ChunkDraft`, `TablePlan` (`table_id`, `grid`, `summary`),
`ChunkPlan` (`drafts`, `tables`), `Unit`, `Pack`, `Piece`, `Links`, `FLAG_OVERSIZE`,
`FLAG_ROW_SPLIT`, `SPLITTERS`, `pack`, `split_oversize`, `placement_for`, `occurrences`,
`links`, `native_of`; `split_sentences` and `ABBREVIATIONS` (`ingest/sentences.py`).
`chunker_version` and `chunk` are not here: the plan's Interfaces list them in the same block,
but their tests are Task 24's (`test_chunker_version_hashes_settings__ING_207`), so they belong
in `ingest/chunker.py`.

## Requirements covered by passing tests

The task carries ING-200, ING-202 and ING-243 (their map rows are Tasks 24 and 22).

| Test | Requirement |
|---|---|
| `tests/ingest/test_drafts.py::test_packing_fills_to_target_never_past_maximum__ING_202` | ING-202 (steps 5 and 7) |
| `test_drafts.py::test_oversize_split_sentence_then_whitespace_then_characters__ING_202` | ING-202 (step 6) |
| `test_drafts.py::test_overlap_bounded_by_setting__ING_200` | ING-200 (step 6's overlap) |
| `test_drafts.py::test_draft_fields_complete__ING_200` | ING-200 (step 10, the hand-off fields) |
| `test_drafts.py::test_draft_and_settings_refuse_inconsistent_values__ING_200` | ING-200 (the guards) |
| `test_drafts.py::test_occurrences_and_links_follow_the_emit_rule__ING_200` | ING-200 (step 10; D-106) |
| `test_drafts.py::test_placement_for_a_span__ING_200` | ING-200 (step 10's placement) |
| `tests/ingest/test_sentences.py::test_sentence_splitter_abbreviations_and_cjk__ING_243` (21 cases) | ING-243 (the splitter its fallback packs with) |
| `test_sentences.py::test_sentence_splitter_language_abbreviations_and_empty__ING_243` | ING-243 |
| `test_sentences.py::test_sentence_offsets_cover_text_exactly__ING_243` | ING-243 |

10 test functions, 30 collected items (7 in `test_drafts.py`, 23 in `test_sentences.py`). Each
runs in under 5 ms; none starts a process, so none is marked.

## Red runs

Red run 1, before either module existed (`uv run pytest -n 0 -p no:randomly
tests/ingest/test_drafts.py tests/ingest/test_sentences.py -q`): both files failed collection
with `ModuleNotFoundError: No module named 'retrellysrag.ingest.sentences'`. That shows only that
the API was new, so a second red run was made.

Red run 2, with both modules written as the final types plus naive stub functions and no guards
(`split_sentences` returning the whole text as one span, `pack` one pack per unit,
`split_oversize` one piece, `placement_for` no lines, `occurrences` all 0, `links` all None):
`26 failed, 3 passed`. The failures were assertions, for example:

```
FAILED tests/ingest/test_drafts.py::test_packing_fills_to_target_never_past_maximum__ING_202
E       At index 0 diff: (0, 0, 4) != (0, 1, 9)
FAILED tests/ingest/test_drafts.py::test_oversize_split_sentence_then_whitespace_then_characters__ING_202
E       assert [30] == [10, 10, 10]
FAILED tests/ingest/test_drafts.py::test_overlap_bounded_by_setting__ING_200
FAILED tests/ingest/test_drafts.py::test_draft_fields_complete__ING_200
E       AssertionError: assert 'ch_0f85f7610dc2723d21817a3f' != 'ch_0f85f7610dc2723d21817a3f'
FAILED tests/ingest/test_drafts.py::test_draft_and_settings_refuse_inconsistent_values__ING_200
E       Failed: DID NOT RAISE ValueError
FAILED tests/ingest/test_drafts.py::test_occurrences_and_links_follow_the_emit_rule__ING_200
E       At index 1 diff: 0 != 1
FAILED tests/ingest/test_drafts.py::test_placement_for_a_span__ING_200
E       At index 0 diff: None != 3
FAILED tests/ingest/test_sentences.py::test_sentence_splitter_abbreviations_and_cjk__ING_243[Dr. Smith arrived. He sa]
E         At index 0 diff: 'Dr. Smith arrived. He sat down.' != 'Dr. Smith arrived. '
FAILED tests/ingest/test_sentences.py::test_sentence_splitter_language_abbreviations_and_empty__ING_243
```

The 3 that passed on the stub were the `no stop at all` and `one line\nnext line` cases (one
sentence is right for them) and `test_sentence_offsets_cover_text_exactly__ING_243` (one span
covers any text); each is backed by the planted faults below.

While making the tests pass, four test texts were found not to test what they meant and were
fixed in the test, not the code: sentences that began with a lower-case word or ended in a
single letter were one sentence under the splitter's continuation and initial rules, so the
split ran the word path instead of the sentence path. They now start with a capital and use
two-letter words, and a case was added where words packed to the target would cut a sentence
that sentence packing keeps whole (planted fault D10 fails on it).

## Guards and branches

| Guard or branch (`src/`) | Failure it prevents | Test | Mutant it fails on |
|---|---|---|---|
| `pack`: add a unit only while the span stays at or below the target | packs filled to the maximum, not the target (step 5) | `test_packing_fills_to_target_never_past_maximum__ING_202` | D1 |
| `pack`: an indivisible unit above the maximum is its own pack, flagged `oversize` | an indivisible unit split, or not flagged (ING-202) | same | D2 |
| `pack`: a splittable unit above the maximum goes to `split_oversize` | a chunk above the maximum (ING-202) | same | D3 |
| `pack`: a final pack below the minimum merges into the one before | small tails kept (step 7) | same | D4 |
| `pack`: the merge only when the result is within the maximum | a merged chunk above the maximum | same | D5 |
| `_overlap`: at most `overlap` tokens | overlap past the setting | `test_overlap_bounded_by_setting__ING_200` | D6 |
| `_overlap`: never the whole previous piece | a piece repeated whole, no progress | same | D7 |
| `_overlap`: whole sentences only | a word group of a cut sentence repeated | same | D8 |
| `_overlap`: overlap plus the next fragment within the maximum | a piece above the maximum | same | D9 |
| `_fragments`: a sentence within the maximum is kept whole | sentences cut at words needlessly | same, and the oversize test | D10 |
| `_word_split`: a word above the maximum is cut at characters | a piece above the maximum | `test_oversize_split_sentence_then_whitespace_then_characters__ING_202` | D11 |
| `_char_split`: the largest cut at or below the target | pieces smaller than the target | same | D12 |
| `_fragments`: sentence spans trimmed | whitespace at a chunk's edges | same | D13 |
| `_piece`: a piece above the maximum (one heavy character) flagged `oversize` | an unflagged oversize chunk (ING-202) | same | D14 |
| `ChunkDraft`: the span holds the text, start not negative | a draft that breaks DAT-010 | `test_draft_and_settings_refuse_inconsistent_values__ING_200` | D15, D16 |
| `ChunkSettings`: maximum at least the target; minimum between 0 and the target; overlap at least 0 and below the target (which also keeps the target at 1 or more); a known splitter; `wide_columns` at least 1; `max_error_fraction` from 0 to 1 | packing with settings no chunk can meet | same | D18 to D23 |
| `occurrences`: keyed by text and heading path | D-106's count across headings | `test_occurrences_and_links_follow_the_emit_rule__ING_200` | D24 |
| `links`: a later row-group chunk's parent is the table's first | step 10's table parent | same | D25 |
| `links`: other chunks' parent is the section's first | no parent links | same | D26 |
| `native_of`: flags merged into `native.flags` | ING-143 and ING-202 flags lost | `test_draft_fields_complete__ING_200` | D27 |
| `placement_for`: last line from the span's last character | off-by-one line ends | `test_placement_for_a_span__ING_200` | D28 |
| `placement_for`: regions clipped to the span, others dropped | boxes of text outside a piece | same | D29 |
| `placement_for`: byte range only for whole code blocks | a piece claiming a whole block's bytes | same | D30 |
| `placement_for`: no half byte range | `byte_start` null with `byte_end` set | same | D31 |
| `placement_for`: a table, figure or symbol id only when every covered block shares it | a chunk over two tables named after the first | same | D32 |
| `placement_for`: an empty span finds the zero-width block at it | a figure chunk with no figure id | same | D33 |
| `placement_for`: an empty extracted text has no lines | line 0 | same | D34 |
| `placement_for`: `page_end` falls back to `page_start` | a page range with no end | same | D35 |
| splitter: abbreviation list; dotted abbreviations; initials; lower-case continuation; ellipsis; CJK stops; blank line; language list; language subtag; whitespace after a stop; closers; no empty last span; openers stripped | wrong sentence boundaries (step 6) | `test_sentences.py` | S1 to S13 |

Removed while testing: a `target < 1` check in `ChunkSettings` survived its own removal (D17)
because the overlap rule already refuses it, and a single-character branch in `_char_split`
repeated what the binary search does. Both are gone; a comment states the first. The
`overlap == 0` shortcut in `_overlap` is kept as a shortcut: removing it changes no result,
because no sentence counts 0 tokens under the overlap.

## Planted faults

Each fault is a one-line or one-statement change to `src/`, planted in a scratch worktree of
HEAD (`git worktree add --detach <dir> HEAD`) with the four files copied in. A script replaced
the exact text once (refusing when it did not occur exactly once), ran the file's tests,
restored the file, and printed the result. Command per fault, from the worktree:
`PYTHONDONTWRITEBYTECODE=1 PYTHONPATH=<dir>/src:<dir> .venv/bin/python -m pytest -p no:randomly
-n 0 -q -x <test file>` (the repository's `.venv`). Baseline in the worktree with no fault:
7 passed (`test_drafts.py`) and 23 passed (`test_sentences.py`). The worktree was removed
afterwards (`git worktree remove --force <dir>`).

| Fault | Change | Result: first failing test |
|---|---|---|
| D1 | `joined <= settings.target` to `<= settings.maximum` | failed: `test_packing_fills_to_target_never_past_maximum__ING_202` |
| D2 | `if unit.indivisible:` to `if False:` | failed: same |
| D3 | `if n > settings.maximum:` to `... and unit.indivisible:` | failed: same |
| D4 | `packs[-1].token_count < settings.minimum` to `< 0` | failed: same |
| D5 | `if merged <= settings.maximum:` to `if True:` | failed: same |
| D6 | overlap bound `> settings.overlap` to `> settings.overlap * 2` | failed: `test_overlap_bounded_by_setting__ING_200` |
| D7 | `range(1, len(previous))` to `range(1, len(previous) + 1)` | failed: same |
| D8 | the `not candidate[0].sentence` break removed | failed: same |
| D9 | the loop dropping overlap above the maximum removed | failed: same |
| D10 | `if tokens.count(text[a:b]) <= settings.maximum:` to `if False:` | failed: same |
| D11 | `if tokens.count(text[ws:we]) > settings.maximum:` to `if False:` | failed: `test_oversize_split_sentence_then_whitespace_then_characters__ING_202` |
| D12 | `<= target` in the binary search to `< target` | failed: same |
| D13 | `_trimmed(...)` to the untrimmed span | failed: same |
| D14 | `_piece` never flags `oversize` | failed: same |
| D15 | the `ChunkDraft` span check to `if False:` | failed: `test_draft_and_settings_refuse_inconsistent_values__ING_200` |
| D16 | `self.char_start < 0 or` removed | failed: same |
| D17 | `if self.target < 1:` to `if False:` | **passed** (survived): the guard was redundant and was removed |
| D18 | `if self.maximum < self.target:` to `if False:` | failed: same |
| D19 | the minimum check to `if False:` | failed: same |
| D20 | `0 <= self.overlap < self.target` to `<= self.target` | failed: same |
| D21 | the splitter check to `if False:` | failed: same |
| D22 | the `wide_columns` check to `if False:` | failed: same |
| D23 | the `max_error_fraction` check to `if False:` | failed: same |
| D24 | `key = (d.text, d.heading_path)` to `(d.text, ())` | failed: `test_occurrences_and_links_follow_the_emit_rule__ING_200` |
| D25 | the table-first parent branch to `if False:` | failed: same |
| D26 | `parent = None if first == i else first` to `parent = None` | failed: same |
| D27 | `if draft.flags:` to `if False:` | failed: `test_draft_fields_complete__ING_200` |
| D28 | `_line_of(text, end - 1)` to `_line_of(text, end)` | failed: `test_placement_for_a_span__ING_200` |
| D29 | regions kept whole and unclipped | failed: same |
| D30 | `whole = bool(covered) and ...` to `whole = bool(covered)` | failed: same |
| D31 | the half-byte-range reset removed | failed: same |
| D32 | `table_id` from the first covered block | failed: same |
| D33 | the zero-width-span branch of `_covered` removed | failed: same |
| D34 | `if line_count(text) == 0:` to `if False:` | failed: same |
| D35 | no `page_start` fallback for `page_end` | failed: same |
| S1 | the abbreviation-list test removed | failed: `test_sentence_splitter_abbreviations_and_cjk__ING_243[Dr. Smith arrived. He sa]` |
| S2 | the dotted-abbreviation test removed | failed: `...[Use tools, e.g. Hammers ]` |
| S3 | the initial rule to `if False:` | failed: `...[J. R. Tolkien wrote it. ]` |
| S4 | the lower-case continuation to `if False:` | failed: `...[Call ext. and wait. Ok.]` |
| S5 | the ellipsis rule to `return True` | failed: `...[He waited... Then he lef]` |
| S6 | the CJK loop removed | failed: the `これは文です。...` case |
| S7 | the blank-line loop removed | failed: `...[Title line\n\nBody text he]` |
| S8 | no per-language list | failed: `test_sentence_splitter_language_abbreviations_and_empty__ING_243` |
| S9 | the language subtag not stripped | failed: same |
| S10 | `(\s+)` after a stop to `(\s*)` | failed: `...[Pi is 3.14 today. Yes.]` |
| S11 | closers not skipped after a stop | failed: `...[He said "Stop." Then he ]` |
| S12 | `if cut < len(text):` to `if True:` | failed: the `これは文です。...` case (an empty last span) |
| S13 | openers kept on the word before a stop | failed: `...[Ask (Dr. Smith) now. Ok.]`; it first survived, and that case was added |

47 faults caught in the final run; D17 survived and its guard was removed.

## Commands run

| Command | Result |
|---|---|
| `uv run pytest -n 0 -p no:randomly tests/ingest/test_drafts.py tests/ingest/test_sentences.py -q` | 30 passed |
| `uv run pytest --suite pipeline -q` | 829 passed (last run, after every test of this task was in place) |
| `uv run ruff check` and `uv run ruff format --check` on the four files | all checks passed; 4 files already formatted |
| `uv run ruff check` (whole tree) | exit 1: 9 findings, all in Task 16's in-progress files (`ingest/parse_pool.py`, `ingest/parse_child.py`, `tests/ingest/test_parse_pool.py`) |
| `uv run ruff format --check` (whole tree) | exit 1: 3 files would be reformatted; none of the four files is among them |
| `uv run pytest -q` (Python 3.13, full parallel run) | 3017 passed, 15 failed, 6 errors in 134 s; every failure and error is in `tests/ingest/test_parse_pool.py` (Task 16, in progress beside this task) |
| `uv run pytest --serial -q` (3.13) | 9 passed |
| `uv run --isolated --python 3.12 pytest tests/ingest -q` | 372 passed, 1 failed: `test_parse_pool.py::test_child_gets_scrubbed_environment__ING_103__SEC_090` (Task 16) |
| `uv run --isolated --python 3.12 pytest -n 0 -p no:randomly tests/ingest/test_drafts.py tests/ingest/test_sentences.py -q` | 30 passed |
| `uv run pytest tests/docs/test_publishable.py -n 0 -q` (after this report was written) | 167 passed |

## Deviations and assumptions

1. **Emit helpers beyond "packing helpers".** `occurrences`, `links`, `native_of` and
   `placement_for` are here, not in Task 24. Choice 8 gives this module "the same identity rule
   (MST-062, D-106)" for every chunker, and the code chunker's drafts (Task 22) never pass
   through Task 24's `chunk`; one function for occurrence and links keeps D-106's count and step
   10's links the same for code, tables and text. Task 24 and Task 27 call them.
2. **`TablePlan` fields** (`table_id`, `grid`, `summary`) are this task's choice: the plan names
   the type and "row groups and summary" only. A table's row-group chunks are the drafts whose
   placement names its `table_id` (not a second list), so a draft is never held twice. Task 23
   may add fields.
3. **`pack` works on one run of units.** Spec 03 section 11 step 5: "A chunk never spans two
   sections and never contains a special unit. Packing restarts at each section." The caller
   passes the units of one section between special units; the tail rule of step 7 ("A final
   chunk below the minimum merges into the previous chunk of its section") then applies to the
   last pack of that run. See spec question 1.
4. **An oversize atom's pieces are packed among themselves**, not with the atoms beside it
   (step 6: "pieces are packed to the target"); the open chunk before it is closed.
5. **Sizes are counted on the span, not summed** (ING-203: "Chunk size is measured on `text`
   only"), so the separators between blocks count as the tokenizer counts them.
6. **Overlap counts toward the piece's size**, and is dropped from the front when overlap plus
   the next fragment would pass the maximum (ING-202 outranks step 6's "up to that many
   tokens"). It never repeats a whole piece.
7. **The character cut uses a binary search** for the largest prefix within the target, which
   assumes a longer prefix never counts fewer tokens. Each cut it returns was counted within the
   target, or is one character (flagged `oversize` when that character alone passes the
   maximum), so the assumption can make a piece smaller than it could be, never larger.
8. **`pysbd`.** `ChunkSettings` accepts `pysbd` (spec 12 registers it), but the `[sentences]`
   extra does not exist yet, so `split_oversize` uses the built-in splitter for both names. See
   spec question 2.
9. **`placement_for`'s `native`** is the first covered block's (a chunk is addressed where it
   starts); spec 01 section 7.2 names per-format native parts but no rule for a chunk over
   several blocks. A chunker that needs a range (CSV row range, notebook cell range) sets its
   own.
10. **Region ranges in `PlacementDraft` are offsets into the extracted text** (spec 01's chunk
    region: "The part of the extracted text this box covers"), moved from the block-relative
    ranges of `blocks.Region` and clipped to the span; a region with no range is kept as it is.
11. **The splitter's rules** beyond the plan's list (lower-case continuation, initials, dotted
    abbreviations, blank lines, a `de` and `fr` list) are this task's; `language` selects the
    extra list by its primary subtag.

## Spec questions

1. Step 7 says "a final chunk". Read here as the last chunk of each run of text atoms between
   special units of a section (a merge across a special unit would put the unit inside a text
   chunk, which step 5 forbids). The plan's test text says "a pack under the minimum merges with
   its neighbour within the same section"; the spec's "final" was followed, and a small pack
   that is not last stays (tested).
2. `ingest.chunk.sentence_splitter = pysbd` when the extra is absent: spec 03 says the splitter
   is "`pysbd` when that extra is installed and chosen" and nothing about chosen but absent.
   The built-in splitter is used, while `chunker_version` (Task 24) hashes the setting's value;
   so a corpus set to `pysbd` would change its chunker version when the extra arrives. The phase
   that adds the extra should decide.
3. A figure chunk of an empty extracted text (DAT-104: "The empty text has `line_count` 0") has
   no line, but `chunk_placements.line_start` is `NOT NULL` in `0002_m1.sql`.
   `PlacementDraft` keeps `None`; Task 24 or Task 27 must choose what such a placement stores.

## CH rows proposed

None: no plan, spec or kickoff text was changed.

## Not completed

Nothing in the task is left. The whole-tree runs are not clean because of Task 16's
in-progress files, which this task does not own (see Commands run).
