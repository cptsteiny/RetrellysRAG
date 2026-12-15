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

## FB-U14

Fix round for review unit U14 (`docs/plans/reviews/m1-p2-u14-drafts.md`), findings U14-F1 to
U14-F10 and step 7; U14-F11 is Task 27's and is not in this round. Spec inputs: CH-097 (commit
ebae1d8) and ING-204 (commit 3285e96, CH-100). macOS, Python 3.13 unless stated.

### Files changed

| File | Change |
|---|---|
| `src/retrellysrag/ingest/sentences.py` | Linear stop pattern; one abbreviation list; no `language`; dotted abbreviations of letters only; sentence-opener rule for single letters |
| `src/retrellysrag/ingest/drafts.py` | `effective_splitter` and `SplitterChoice`; `ChunkSettings` refuses a splitter that cannot run; no `language` on `split_oversize` and `pack`; `PlacementIndex` and the new `placement_for(index, start, end)`; flags union; `native_of` keeps tuple flags; module `lru_cache` removed |
| `src/retrellysrag/config/keys_ingest.py` | `target_tokens` and `wide_columns` minimum 1; `CHUNK_SIZE_RULE` (`min_tokens` <= `target_tokens` <= `max_tokens`) on the three keys |
| `tests/ingest/test_sentences.py`, `tests/ingest/test_drafts.py`, `tests/config/test_keys_ingest.py` | Tests below; existing calls lose `language`; `test_placement_for_a_span__ING_200` builds an index and now expects a piece's byte range; `test_ingest_key_ranges__CFG_102` reads minimum 1 for the two keys and checks ranges with `cross_key=False`; the overlap test writes `max_tokens = 1000` before its target of 700 |

### Findings, fixes and tests

| Finding | Fix | Test (all pass) |
|---|---|---|
| U14-F1 quadratic stop pattern | `_END` starts a stop run only at its first stop: `(?<![.!?])([.!?]+)...`. The other patterns of both files were checked: `_CJK_END` and `_BLANK_LINE` cannot fail after a partial run (`[ \t]*` excludes `\n`), `_DOTTED` consumes two characters per repeat, `_NEXT_WORD` and `_WORD` (`\S+`) scan each word once, and `_word_before` scans words that are disjoint between matches. All linear | `test_sentences.py::test_long_stop_runs_split_in_linear_time__ING_200` (8 shapes: runs of `.`, `!`, `?`, `.!?`, `.)` pairs, a blank-line prefix of 40,000 spaces, a 40,000-character word before `. Y`, a 40,000-character dotted word; bound 2.0 s each, the linear code takes milliseconds); `test_stop_runs_keep_their_spans__ING_200` (spans on text with stop runs) and the existing `CASES` |
| U14-F2 packing bounds | Tests only (code right) | `test_drafts.py::test_packing_bounds_are_inclusive__ING_202`: `[4, 6]` joins at the target; a 16-word splittable unit stays whole and unsplit; `[9, 2]` merges; `[9, 4]` stays; `[13, 3]` merges at 16; `[14, 3]` does not |
| U14-F3 one list (CH-097) | `ABBREVIATIONS` is the union of the English, German and French lists; `split_sentences(text)`, `split_oversize(...)` and `pack(...)` take no `language` (no caller needs it, so the result cannot depend on it) | `test_sentences.py::test_one_abbreviation_list_for_every_language__ING_172__ING_201` (signature is `text` only; `Nr.`, `bzw.`, `Mme.`, `Mr.`, `z.B.` hold in one call); `test_drafts.py::test_oversize_split_independent_of_language__ING_201` (the review's probe gives the `de` pieces; neither helper has a `language` parameter) |
| U14-F4 nested code blocks, partial byte range | `placement_for` takes `symbol_path` and `native` from the innermost block holding the span (shortest; of equal ones the later); each byte edge comes from the innermost block with a byte range holding it: exact at block edges, mapped inside a block when the block's byte length equals its text in `encoding` (default `utf-8`, a `PlacementIndex` argument) with every line break one byte or every one two; else no range (both ends or neither) | `test_code_placement_in_nested_blocks__ING_242[False/True]` (LF and CRLF originals, `é` two bytes: the method chunk gives `A.f` and its bytes; class; class line; a piece; a piece across a line break; a span over class and function); `test_code_piece_bytes_need_a_consistent_block__ING_242` (latin-1 bytes under `utf-8` give none; `encoding="latin-1"` maps) |
| U14-F5 quadratic placements | `PlacementIndex(assembled)` is built once: newline offsets, line count, blocks sorted by start with a max-end segment tree, empty blocks by position; the byte counts per character are built on first need. A placement reads only the blocks it reports. No module-level cache | `test_placement_work_grows_linearly__ING_200` (counts characters read by whole-text scans and block field reads, 400 against 1,600 blocks, must grow under 6 times; it reads 7,600 and 30,400, exactly 4 times; HEAD read 10,519,688 and 172,639,688); `test_placement_keeps_no_text_after_the_call__ING_200` (the text's reference count is back to its start after the index is dropped) |
| U14-F6 / ING-204 | `_key(TARGET_KEY, "int", 350, minimum=1, rules=(OVERLAP_RULE, CHUNK_SIZE_RULE))`, `_key("ingest.tables.wide_columns", "int", 12, minimum=1)`, `CHUNK_SIZE_RULE` on `min_tokens`, `target_tokens`, `max_tokens`, modelled on `OVERLAP_RULE`. `ChunkSettings`' guards are kept | `test_keys_ingest.py::test_chunk_size_bounds_and_cross_key_rule__ING_204` (each key alone that breaks the rule is refused through `write_user`, file bytes unchanged, `detail.expected` names the three keys; minimum = target = maximum accepted; a corpus write of target 600 refused on the defaults; at load the user layer's target and its valid minimum are ignored and the defaults supply the three; a corpus `max_tokens` of 300 under a user target of 400 is ignored with one `CFG_KEY_IGNORED` notice, reason `invalid_value`, the user value applies; when the user layer breaks the rule too, its target is ignored at its load and the corpus maximum is then ignored against the default target, so the defaults apply; a valid corpus pair applies); `test_chunk_sizes_at_least_one__ING_204` (0 refused on the key's check and through `write_user`, file unchanged; a 0 in the file is ignored at load) |
| U14-F7 effective splitter | `effective_splitter(chosen, *, runnable=RUNNABLE_SPLITTERS) -> SplitterChoice(name, missing_extra)`: `pysbd` while not runnable gives `builtin` and `missing_extra="sentences"`; `RUNNABLE_SPLITTERS = ("builtin",)` in this release. `ChunkSettings` refuses a splitter that cannot run, so settings that name `pysbd` cannot reach `chunker_version` | `test_effective_splitter_is_the_one_that_runs__ING_207__ING_132` |
| U14-F8 flags | `native.flags` is the union, in document order (the holder's first when it is not covered), of every covered block's list or tuple of text flags; `native_of` keeps a tuple | `test_flags_are_the_union_of_covered_blocks__ING_095__ING_202` |
| U14-F9 numbers and letters | `_DOTTED` takes letters only (`[^\W\d_]`), so `3.5` and `4.2.1` are numbers; a single letter before `.` is an initial unless the next word is in `SENTENCE_OPENERS` (a short English, German and French list of sentence openers, single letters left out) | `test_numbers_and_letters_end_sentences__ING_200` (the four texts split; `by J. Smith`, `J. A. Smith`, `e.g. This` do not) |
| U14-F10 three survivors | Tests only | `test_overlap_never_repeats_a_word_group__ING_200` (a `Letters` counter: the piece `x cc. Ok.` repeats only `Ok.`); `test_tail_merged_into_a_split_piece_keeps_split__ING_200`; `test_page_end_is_the_latest_page__ING_200` |
| Step 7 (CH-097) | Checked: `pack` takes one run of text units and merges that run's last pack, so each run's small last chunk merges; docstring says so | F2's `[9, 2]`, `[9, 4]`, `[13, 3]`, `[14, 3]` cases and the existing `[9, 9, 2]`, `[9, 15, 2]`, `[9, 3, 9, 9]` |

What the single-letter rule does not cover (U14-F9): a letter that ends a sentence before a word
outside the opener list stays an initial (`Take vitamin C. Rest now.` is one sentence), and an
initial before an opener splits (`J. The Smith`). The module docstring records both.

### Red run (before any `src/` change)

Config, in the tree on the unchanged `keys_ingest.py`
(`uv run pytest -n 0 -p no:randomly -q tests/config/test_keys_ingest.py`): 4 failed, 18 passed,
including `test_ingest_key_ranges__CFG_102` (`assert 0 == 1`, the `wide_columns` minimum) and
`DID NOT RAISE RagError` for the size rule. After the coordinator's ING-204 renames the same file
was run against HEAD's `keys_ingest.py` in a scratch worktree: `test_ingest_key_ranges__CFG_102`,
`test_chunk_sizes_at_least_one__ING_204` and `test_chunk_size_bounds_and_cross_key_rule__ING_204`
failed (`assert 0 == 1`, `DID NOT RAISE RagError`), 18 passed.

Drafts and sentences, scratch worktree at HEAD with the new test files and a shim (the calls pass
`language=None`, `PlacementIndex` is the identity, `effective_splitter` raises), so the old code
is reached past the changed signatures: 18 failed, 40 passed. Behaviour failures:

| Test | Failure on HEAD |
|---|---|
| `test_long_stop_runs_split_in_linear_time__ING_200` (`.`, `!`, `?`, `.!?`) | `assert 8.56 < 2.0`, 8.49, 8.34, 8.38 s |
| `test_numbers_and_letters_end_sentences__ING_200` (4 texts) | one span each, e.g. `['Take vitamin C. Then rest.']` |
| `test_oversize_split_independent_of_language__ING_201` | `['Siehe Nr.', ...]`: the split after `Nr.` |
| `test_placement_for_a_span__ING_200` | `('f', None, None) == ('f', 40, 43)` |
| `test_code_placement_in_nested_blocks__ING_242` | `(None, None, None) == ('A.f', 13, 46)` and `('A.f', 14, 49)` |
| `test_code_piece_bytes_need_a_consistent_block__ING_242` | `(None, None) == (0, 5)` |
| `test_flags_are_the_union_of_covered_blocks__ING_095__ING_202` | `{'paragraph': 1} == {..., 'flags': [...]}` |
| `test_placement_work_grows_linearly__ING_200` | `172639688 < 6 * 10519688` |
| `test_placement_keeps_no_text_after_the_call__ING_200` | `assert 4 == 2` (the `lru_cache` holds the text) |
| `test_one_abbreviation_list_for_every_language__ING_172__ING_201` | `['text', 'language'] == ['text']` |
| `test_effective_splitter_is_the_one_that_runs__ING_207__ING_132` | API new (`NotImplementedError` from the shim); behaviour shown by D1 and D2 below |

The F2 and F10 tests passed on HEAD, as expected; their planted faults are below.

### Planted faults

Command for each row: a scratch worktree (`git worktree add --detach <dir> HEAD`), the one-line
change in `src/`, then `PYTHONDONTWRITEBYTECODE=1 PYTHONPATH=<dir>/src:<dir> .venv/bin/python -m
pytest -p no:randomly -p no:cacheprovider -n 0 -q <test file>`; the worktree was removed
afterwards. Rows H1 to H8 ran on HEAD's code (the tests pass there), the rest on the fixed code
copied into the worktree.

| Row | Fault | Test file | Result |
|---|---|---|---|
| H1 | `joined <= settings.target` to `<` (U14-F2 a) | `test_drafts.py` | `test_packing_bounds_are_inclusive__ING_202` FAILED |
| H2 | `n > settings.maximum` to `>=` (b) | same | same test FAILED |
| H3 | `len(packs) >= 2` to `> 2` (c) | same | same test FAILED |
| H4 | tail `< settings.minimum` to `<=` (d) | same | same test FAILED |
| H5 | `merged <= settings.maximum` to `<` (e) | same | same test FAILED |
| H6 | `candidate[0].sentence` to `candidate[-1]` | same | `test_overlap_never_repeats_a_word_group__ING_200` FAILED |
| H7 | merged pack `split=False` | same | `test_tail_merged_into_a_split_piece_keeps_split__ING_200` FAILED |
| H8 | `page_end` from the last covered block | same | `test_page_end_is_the_latest_page__ING_200` FAILED |
| S1 | lookbehind removed from `_END` | `test_sentences.py` | the 4 stop-run shapes FAILED (about 8.4 s each) |
| S2 | `_DOTTED` back to `\w` | same | `3.5.` and `4.2.1.` cases FAILED |
| S3 | single letter: `return False` (no opener rule) | same | `vitamin C.` and `I.` cases FAILED |
| S4 | single letter: `return True` (always ends) | same | `J. R. Tolkien`, `by J. Smith`, `J. A. Smith` FAILED |
| S5 | `"nr"` dropped from the list | `test_sentences.py`, `test_drafts.py` | both F3 tests FAILED |
| S6 | `"mme"` dropped from the list | `test_sentences.py` | the F3 test FAILED |
| D1 | `effective_splitter` returns the choice always | `test_drafts.py` | `test_effective_splitter_is_the_one_that_runs__ING_207__ING_132` FAILED |
| D2 | `ChunkSettings` checks `SPLITTERS` again | same | same test FAILED |
| D3 | `native` from the first covered block, not the holder | same | `test_code_placement_in_nested_blocks__ING_242` both FAILED |
| D4 | `symbol_path` from `_one` only | same | same, both FAILED |
| D5 | holder is the outermost block | same | same, both FAILED |
| D6 | no two-byte line-break step | same | `[True]` FAILED |
| D7 | no byte-length consistency check | same | `test_code_piece_bytes_need_a_consistent_block__ING_242` FAILED |
| D8 | edge byte tried from the outermost block first | same | SURVIVED: equivalent mutant. The loop goes on to the next block when one cannot map, and two blocks that both map give the same byte, so the order changes the work, not the result |
| D9 | start edge looked up as an end edge | same | 4 tests FAILED |
| D10 | `encoding` ignored (always `utf-8`) | same | `test_code_piece_bytes_need_a_consistent_block__ING_242` FAILED |
| D11 | flags from the base block only | same | `test_flags_are_the_union_of_covered_blocks__ING_095__ING_202` FAILED |
| D12 | `_flags` takes lists only | same | same test FAILED |
| D13 | per-call `line_count(index.text)` | same | `test_placement_work_grows_linearly__ING_200` FAILED |
| D14 | `page_end` last covered (fixed code) | same | `test_page_end_is_the_latest_page__ING_200` FAILED |
| D15 | `covered` scans every block | same | `test_placement_work_grows_linearly__ING_200` FAILED |
| C1 | `CHUNK_SIZE_RULE` holds always | `test_keys_ingest.py` | `test_chunk_size_bounds_and_cross_key_rule__ING_204` FAILED (removing the rule from one key's spec instead fails the registry's own check that every key of a rule carries it, so 18 tests fail at import) |
| C2 | `low <= target` dropped | same | same test FAILED |
| C3 | `target <= high` dropped | same | same test FAILED |
| C4 | bounds strict (`<`) | same | same test FAILED |
| C5 | `target_tokens` minimum 0 | same | `test_ingest_key_ranges__CFG_102`, `test_chunk_sizes_at_least_one__ING_204` FAILED |
| C6 | `wide_columns` minimum 0 | same | the same two FAILED |

### Guards and branches added

| Guard or branch | Named failure | Test | Mutant it fails on |
|---|---|---|---|
| `_END` lookbehind | U14-F1 quadratic backtracking | `test_long_stop_runs_split_in_linear_time__ING_200` | S1 |
| `_DOTTED` letters only | U14-F9 numbers | `test_numbers_and_letters_end_sentences__ING_200` | S2 |
| opener rule for a single letter | U14-F9 letters | same, and `CASES` | S3, S4 |
| `ChunkSettings` runnable-splitter check | U14-F7 hash names a splitter that did not run | `test_effective_splitter_is_the_one_that_runs__ING_207__ING_132` | D2 |
| `effective_splitter` fallback | U14-F7 | same | D1 |
| holder (innermost) | U14-F4 nested blocks | `test_code_placement_in_nested_blocks__ING_242` | D3, D4, D5 |
| byte-length consistency check and CRLF step | U14-F4 wrong bytes for a piece | `test_code_piece_bytes_need_a_consistent_block__ING_242`, `[True]` | D7, D6 |
| index (no per-call scan) | U14-F5 | `test_placement_work_grows_linearly__ING_200` | D13, D15 |
| no module cache | U14-F5 retention | `test_placement_keeps_no_text_after_the_call__ING_200` | the HEAD `lru_cache` (red run) |
| flags union, tuple flags | U14-F8 | `test_flags_are_the_union_of_covered_blocks__ING_095__ING_202` | D11, D12 |
| `CHUNK_SIZE_RULE`, minimums of 1 | U14-F6 / ING-204 | the two ING-204 tests | C1 to C6 |

### Other callers of the changed code

`split_sentences` is called only by `drafts._fragments`; `split_oversize`, `pack`,
`placement_for` and `native_of` have no caller outside their tests yet (Tasks 22, 23, 24 and 27
will call them). The size rule reaches every config path through the registry: the user file's
load (`userfile.parse_user_bytes`), `ConfigSnapshot.with_corpus`, `ConfigService.write_user` and
`check_corpus_write`; the `config` suite (all pass) covers each. The fix moves no failure to
another case found: a corpus or user value that broke `ChunkSettings` now stops at the
configuration with `CFG_VALUE_INVALID` or is ignored at load, and `ChunkSettings` keeps its
guards as a bug check.

### Commands run

| Command | Result |
|---|---|
| `uv run ruff check` on the six files | All checks passed |
| `uv run ruff format --check` on the six files | 6 files already formatted |
| `uv run pytest --suite pipeline --suite config -q` | 1118 passed, 1 skipped |
| `uv run --isolated --python 3.12 pytest tests/ingest/test_drafts.py tests/ingest/test_sentences.py tests/config/test_keys_ingest.py` | 79 passed |
| `uv run pytest tests/ingest/test_drafts.py tests/ingest/test_sentences.py tests/config/test_keys_ingest.py --durations=5` | 79 passed; slowest call 0.06 s, so no marker is needed |
| `uv run pytest tests/docs/test_publishable.py` | 167 passed |

Other agents were working in the same tree, so only these suites were run, not the whole tree or
the serial pass.

### Deviations and assumptions

1. **No `language` parameter.** The brief allows one only if callers need it; none does, so
   `split_sentences(text)`, `split_oversize(...)` and `pack(...)` take none, and the test checks
   the signature in place of comparing `de`, `en`, `fr` and None. ING-172: "The language does
   not select sentence-splitter rules". The plan's interface block still shows
   `split_sentences(text: str, *, language: str | None)`; a CH row is proposed below.
2. **`placement_for(index, start, end)`** takes a `PlacementIndex` built once per version
   instead of `Assembled` (U14-F5's suggested fix). Tasks 22, 23, 24 and 27 build one index per
   version and pass it; `PlacementIndex(assembled, encoding=...)` takes the source's encoding
   for code files (a codec without a byte-order mark).
3. **Partial byte ranges** (ING-242: "Each code chunk records ... byte range") are mapped from
   the block's own byte range, assuming the bytes between two characters of one block are the
   encoded characters, plus one per line break when the parser folded `\r\n`. A block whose
   byte length fits neither form gives no range; both ends or neither.
4. **Holder ties**: of blocks with the same range, the later one in the document is the
   innermost (a parser lists a container before what it holds).
5. **ING-132's notice**: there is no notice code for a missing extra in the catalogue, so
   `effective_splitter` returns `missing_extra` and the caller (Task 24 or 27) adds the notice
   and counts the document. Open: which code the notice uses.
6. **Opener list** (U14-F9): a judgement list, one for every language like the abbreviations.

### CH rows proposed

| Files | Change | Why |
|---|---|---|
| `docs/plans/2026-12-10-m1-p2-ingestion.md` (interface block) | `split_sentences(text: str) -> list[tuple[int, int]]`, no `language`; add `effective_splitter`, `SplitterChoice`, `PlacementIndex` and `placement_for(index, start, end)` to the `drafts.py` lines | U14-F3 (CH-097), U14-F5, U14-F7; `docs/plans/reviews/m1-p2-u14-drafts.md` |

### Not completed

Nothing in the round is left. Not changed, as the review raised it as no finding: the character
cut's binary search in `_char_split` starts at the whole remaining span, so one very long word
costs about n log n counts of long prefixes with a tokenizer whose cost grows with the text.

## FB-U14b

Second and last fix round on review unit U14 (`docs/plans/reviews/m1-p2-u14-drafts.md`,
"Re-review of FB-U14" and its audit): U14-R1 and U14-R2. Spec inputs: spec 03 ING-204, spec 12
CFG-103, CFG-110, CFG-251 step 5. macOS, Python 3.13 unless stated.

### The invariant of U14-R1 and its cases

Invariant: after loading, the effective values keep every cross-key rule at once (and every
owner's validator that reads other keys). Each key a load ignores is listed once per layer, as
`invalid_value`. The cases it must hold for, with the test that checks each:

| Case | What must hold | Test |
|---|---|---|
| Probe (1), user file | `target_tokens = 600`, `overlap_tokens = 55`: the size rule drops the target (default 350), so the overlap breaks its rule and is dropped too; effective (350, 0); one `CFG_KEY_IGNORED` per key, reason `invalid_value` | `test_size_rule_drop_rechecks_the_overlap_rule_in_the_user_file__ING_204__CFG_103` |
| Probe (1), corpus layer over an empty user file | the same two corpus keys ignored, effective (350, 0) | `test_size_rule_drop_rechecks_the_overlap_rule_in_the_corpus_layer__ING_204__CFG_103` |
| Probe (2) | user target 20, minimum 10; corpus target 1000, overlap 100: the corpus target and overlap are ignored, effective target 20 (user), overlap 0 (default); `ChunkSettings` builds; one notice per corpus key | same |
| Overlap against a target a lower layer supplies | user file overlap 36 alone ignored against the default 350, 35 kept; corpus overlap 41 over a user target of 400 ignored, 40 kept | both tests above |
| Each rule alone | the size rule and the overlap rule each alone (existing) | `test_chunk_size_bounds_and_cross_key_rule__ING_204`, `test_overlap_rule_at_load_ignores_both_keys__CFG_103`, `test_overlap_tokens_at_most_ten_percent_of_target__CFG_103` |
| The defaults | every rule holds and `ChunkSettings` builds on an empty user file | `test_size_rule_drop_rechecks_the_overlap_rule_in_the_corpus_layer__ING_204__CFG_103` |
| A rule drops a layer whose values another rule had accepted | the size rule (checked second) drops a target the overlap rule (checked first) accepted, in the user file and in the corpus layer; an owner's validator drop that changes the value an earlier validator in the same pass accepted | the probe tests; `test_a_validator_drop_rechecks_the_validators_checked_before_it__CFG_103` |
| Every combination of a small grid | the four chunk keys over (absent, a few values) in the user file (72 files), and every user file that keeps values under 24 corpus layerings: every rule holds, `ChunkSettings` builds, no key ignored twice in a layer | `test_every_cross_key_rule_holds_on_each_small_layering__ING_204__CFG_103` |
| Write path, user file (CFG-251 step 5) | with `target_tokens = 600` in the file (ignored), a write of overlap 55 is refused with `CFG_VALUE_INVALID`, file unchanged; 35 is written | `test_user_write_refused_when_a_dropped_key_breaks_another_rule__ING_204__CFG_103` |
| Write path, corpus layer | with a stored target of 600, `set overlap = 55` is refused, rows and epoch unchanged; 35 is written | `test_corpus_write_refused_when_a_dropped_row_breaks_another_rule__ING_204__CFG_103` |

### Files changed

| File | Change |
|---|---|
| `src/retrellysrag/config/userfile.py` | `parse_user_bytes`: the validator pass and the cross-key rule pass repeat until a pass drops nothing; docstring states it |
| `src/retrellysrag/config/resolver.py` | `ConfigSnapshot.with_corpus`: the same loop; docstring states it |
| `tests/config/test_keys_ingest.py` | Four tests and the helpers `_rules_hold`, `_chunk_settings`, `_ignored_rows`, `_layerings` |
| `tests/config/test_corpus_layer.py` | Two tests and the test-only registry `REG_CHAIN` (keys `t14.a`, `t14.b`, `t14.c`) |
| `tests/ingest/test_drafts.py` | `_placement_work` also counts reads of the index's own lists and maps (`_CountingList`, `_CountingDict`, `_counting_index`), gives the blocks byte ranges and places a piece inside each block too |

No other `src/retrellysrag/config/` file changed. The write paths load through the two loaders:
the user write's `_check_result` (`config/service.py`) parses the file the write would produce
with `parse_user_bytes`, and the corpus write (`storage/settings.py`, `_check_layer_after`)
loads the rows it would leave through `with_corpus`. So the loop closes the user write's gap
with no change there. The corpus write had no gap: `check_corpus_write` runs every rule of the
written key against the effective values before the write (`cross_key=True`), and those values
already lack the stored row the size rule drops. The corpus write test pins that, and the
planted faults below show that each of the two guards alone refuses the write.

### Fixes

| Finding | Fix | Tests (all pass) |
|---|---|---|
| U14-R1 | In both loaders, `while dropped:` around the validator pass and the rule pass. `dropped` is set by any drop in either pass. It ends because each pass that repeats drops at least one key of a finite layer. A dropped key leaves `values`, so it is never dropped or listed again (once per key and layer). A rule whose keys in the layer are all `corpus_meta` facts drops nothing and does not repeat the pass | the six tests in the table above |
| U14-R2 | After the index is built, every list and dict attribute of the `PlacementIndex` (found through `vars`, not by name) is replaced by a counting subclass. A list counts one read per `__getitem__` item (`bisect` reads a list subclass through it, 9 reads for a 1,000-item search) and the whole length per `__iter__`, `__reversed__`, `__contains__`, `index` and `count`. A dict counts the whole length per walk. These counts are added to the text and block counts. The blocks carry byte ranges (`byte_start = char_start`), and each block is placed whole and as an inner piece, so `byte_at` finds both edges (asserted) | `test_placement_work_grows_linearly__ING_200`: 154,556 reads for 400 blocks and 721,572 for 1,600 (4.67 times; the bound stays under 6 times). The counts are exact, not timings, so the bound cannot flake |

### Red run (before any `src/` change)

The new config tests were run in the shared tree on the unchanged loaders
(`uv run pytest -n 0 -p no:randomly -q --tb=line tests/config/test_keys_ingest.py -k "rechecks
or small_layering or dropped_key"`): 4 failed.

| Test | Failure |
|---|---|
| `test_size_rule_drop_rechecks_the_overlap_rule_in_the_user_file__ING_204__CFG_103` | `assert [(350, 'defau... (55, 'user')] == [(350, 'defau...0, 'default')]` |
| `test_size_rule_drop_rechecks_the_overlap_rule_in_the_corpus_layer__ING_204__CFG_103` | `assert [(350, 'defau...55, 'corpus')] == [(350, 'defau...0, 'default')]` |
| `test_every_cross_key_rule_holds_on_each_small_layering__ING_204__CFG_103` | the rule list not empty for the user file `target_tokens = 400`, `overlap_tokens = 40`, `max_tokens = 300` (the overlap rule broken) |
| `test_user_write_refused_when_a_dropped_key_breaks_another_rule__ING_204__CFG_103` | `Failed: DID NOT RAISE RagError` |

In a scratch worktree at HEAD with only the two test files copied in, those four also failed
there, along with `test_a_validator_drop_rechecks_the_validators_checked_before_it__CFG_103`
(`assert {'t14.a': 20, 't14.c': 5} == {'t14.c': 5}`). The result was 5 failed and 53 passed.
`test_corpus_write_refused_when_a_dropped_row_breaks_another_rule__ING_204__CFG_103` passed on
HEAD, as the write-path check above explains. Its power is recorded by M6 below.

After the red run, two expectations in the two probe tests were reordered (`sorted` puts
`overlap_tokens` before `target_tokens`). Both tests had failed earlier, on the effective
values, before they reached those lines.

The U14-R2 test change is to a test of code that is already linear, so its red run is the
planted faults P1 to P3: HEAD's version of the test passes each one, and the new version fails
each one.

### Planted faults

Every row ran in one scratch worktree (`git worktree add --detach <dir> HEAD`, a unique name
under the session scratchpad). The fixed `userfile.py` and `resolver.py` and the three changed
test files were copied in, and so was HEAD's `tests/ingest/test_drafts.py` as
`test_drafts_head.py`. A helper refused to edit unless `<dir>/.git` existed and the file was
under `<dir>`. Each fault was one edit to `src/`, restored from a saved copy after the run. The
command for each row was `PYTHONDONTWRITEBYTECODE=1 PYTHONPATH=<dir>/src:<dir> .venv/bin/python
-m pytest -p no:randomly -p no:cacheprovider -n 0 -q --rootdir=<dir> -c <dir>/pyproject.toml
<tests>`. The baseline of the fixed code in the worktree was 77 passed. The worktree was then
removed (`git worktree remove --force`).

| Row | Fault | Tests run | Result |
|---|---|---|---|
| M1 | `userfile.py`: the rule pass's `dropped = True` removed (one pass of rules, as before) | `test_keys_ingest.py`, `test_corpus_layer.py` | 3 FAILED: the user-file probe test, the grid test, the user write test |
| M2 | `resolver.py`: the rule pass's `dropped = True` removed | same | 2 FAILED: the corpus-layer probe test, the grid test |
| M3 | `userfile.py`: the validator pass's `dropped = True` removed | same | 1 FAILED: `test_a_validator_drop_rechecks_the_validators_checked_before_it__CFG_103` |
| M4 | `resolver.py`: the validator pass's `dropped = True` removed | same | 1 FAILED: the same test |
| M5 | `check_corpus_write`: `reg.validate(..., cross_key=False)` (the direct rule check off) | `test_corpus_layer.py` | 1 FAILED: `test_corpus_write_checked_on_effective_values__CFG_103__CFG_120`. The new corpus write test passes: the loop in `with_corpus` refuses the write through `_check_layer_after` |
| M6 | M5 and M2 together (two lines: both guards off) | same | 2 FAILED: the one above and `test_corpus_write_refused_when_a_dropped_row_breaks_another_rule__ING_204__CFG_103` |
| P1 | `holder` scans every block: `[k for k in range(len(self._starts)) if self._starts[k] <= start and self._ends[k] > end - 1]` | `test_placement_work_grows_linearly__ING_200`, new and HEAD's | new FAILED `(616650, 8313954)`; HEAD's passed |
| P2 | `line_of` as `1 + sum(1 for n in self._newlines if n <= offset - 1)` | same | new FAILED `(1415808, 21113768)`; HEAD's passed |
| P3 | `byte_at` filters `range(len(self._starts))` for both edges (two lines, one fault as the review names it) | same | new FAILED `(1078744, 15906336)`; HEAD's passed |
| D13 | per-call `line_count(index.text)` in `placement_for` | same | new FAILED `(6784956, 109803172)`; HEAD's FAILED |
| D15 | `covered` scans every block: `[k for k in range(len(self._starts)) if self._starts[k] < end and self._ends[k] > start]` | same | new FAILED `(616650, 8313954)`; HEAD's passed. FB-U14's D15 scanned the blocks' fields, which HEAD's test counts; this form scans the index's lists |

### Guards and branches added

| Guard or branch | Named failure | Test | Mutant it fails on |
|---|---|---|---|
| user loader repeats after a rule drop | U14-R1: a size-rule drop leaves an overlap the rule now breaks | the user-file probe test, the grid test, the user write test | M1 |
| corpus loader repeats after a rule drop | U14-R1 in the corpus layer (probe 2: every document fails `ChunkSettings`) | the corpus-layer probe test, the grid test | M2 |
| user loader repeats after a validator drop | a validator drop that changes a value an earlier validator accepted | `test_a_validator_drop_rechecks_the_validators_checked_before_it__CFG_103` | M3 |
| corpus loader repeats after a validator drop | same, corpus layer | same | M4 |
| counting the index's own reads (test) | U14-R2: quadratic scans of the index's lists unseen | `test_placement_work_grows_linearly__ING_200` | P1, P2, P3, D13, D15 |

Today no registry validator reads another key, so M3 and M4 are caught only by the test-only
registry `REG_CHAIN`. In that registry, `t14.a`'s check reads `t14.b` and `t14.c`, and `t14.b`'s
check reads `t14.c`.

### Other callers of the changed code

| Caller | Path | Test |
|---|---|---|
| `ConfigService._reload` (`load_user_file`) | every user-file load | the user-file probe test, the grid test |
| `ConfigService._apply_locked` and `_check_result` (`parse_user_bytes`) | user write, CFG-251 step 5 | `test_user_write_refused_when_a_dropped_key_breaks_another_rule__ING_204__CFG_103` and the existing write tests of the config suite |
| `config/process.py` (`load_user_file` of the default file) | reads `parse_ok` and the `data.home` value, which no cross-key rule holds | config suite (unchanged behaviour) |
| `ConfigSnapshot.with_corpus` from `engine/jobkinds.py` | a corpus job's snapshot | the corpus-layer probe test, the grid test |
| `CorpusSettings._layered` (`storage/settings.py`) | corpus `set` and `unset` checks | `test_corpus_write_refused_when_a_dropped_row_breaks_another_rule__ING_204__CFG_103` and the unset tests of `test_corpus_layer.py` |

This fix moves no failure to another case that I found. A layer that the single pass applied in
part now loses more keys, and only keys whose values broke a rule against the effective values.
An `unset` that the old loader allowed can now be refused, when the removal would leave a key
that the loop then ignores. That is CFG-103's rule, and the existing unset tests pass.

### Commands run

| Command | Result |
|---|---|
| `uv run ruff check` on the five files | All checks passed |
| `uv run ruff format --check` on the five files | 5 files already formatted (after `ruff format` reflowed one test signature) |
| `uv run pytest --suite config --suite pipeline -q` | 1132 passed |
| `uv run --isolated --python 3.12 pytest tests/config tests/ingest/test_drafts.py -q` | 254 passed |
| `uv run pytest -n 0 --durations=6` on the three changed test files | 77 passed; slowest the grid test at 0.50 s and the work test at 0.13 s, so no marker is needed |
| `uv run pytest tests/docs/test_publishable.py` | 167 passed |

Other agents were working in the same tree, so the whole tree and the serial pass were not run.

### Deviations and assumptions

1. **Validators are inside the loop too.** The brief names the cross-key rules. The loaders
   also run owners' validators against the layer's view, and CFG-103 counts those validators
   as owners' rules over other keys. So the loop repeats on a validator drop as well, and the
   invariant covers both.
2. **No change to the corpus write path.** See "Files changed": the direct check of
   `check_corpus_write` already closes it, and the loop adds a second guard (M5, M6).
3. **Order of the notices.** Within one layer, a key ignored in a later pass is listed after
   the keys of the earlier pass. The probe of (1) lists `target_tokens`, then `overlap_tokens`.
   The tests compare sorted lists.

### CH rows proposed

None: no plan, spec or kickoff text changed.

### Not completed

Nothing in the round is left.

## FB-U14c

Last fix round on review unit U14 (`docs/plans/reviews/m1-p2-u14-drafts.md`, "Re-review of
FB-U14b" and its audit), worked against the audit's two written invariants: U14-S1 and U14-S2.
Spec inputs: spec 03 ING-204, spec 12 CFG-103, CFG-110, CFG-251 step 5. macOS, Python 3.13
unless stated.

### The invariants and their cases

**Invariant 1 (U14-S1).** The work-count test of `placement_for` fails every super-linear form
of the index's helpers. Each case is a planted fault that must fail the test. The count is in
exact operations, never time.

| Case | Fault |
|---|---|
| P1 to P3 | `holder`, `line_of`, `byte_at` scan every block or every line break (U14-R2) |
| P4 | `line_of` as `text[:offset].count("\n")` |
| P5 | `_byte_of` as `len(text[:offset].encode(...))` |
| P6 | `line_of` through `re.findall` on a slice |
| P7 | any other method of `str` the module calls on the text (`find`, `rfind`, `index`, `count`, `encode`, `in`, `splitlines`, `split`), applied to a prefix |
| D13, D15 | the report's earlier faults |

**Invariant 2 (U14-S2).** The values a load keeps do not depend on the order the rules are
registered in. Each pass checks every rule against the same view, and drops together the keys
of every rule broken in it.

| Case | What holds |
|---|---|
| (a) | The reviewer's user file (target 100, overlap 20, minimum 200): both rules are broken, so the keys of both are dropped |
| (b) | The FB-U14b cases still hold |
| (c) | Registering the rules in reverse order gives the same result for each case of the FB-U14b grid |

### Result of each case

| Case | Test | Evidence |
|---|---|---|
| P1 | `test_placement_work_grows_linearly__ING_200` | planted fault P1: FAILED `(611562, 8292666)` |
| P2 | same | P2: FAILED `(1410720, 21092480)` |
| P3 | same | P3: FAILED `(1073656, 15885048)` |
| P4 | same | P4: FAILED `(6695720, 108171880)`; HEAD's test passed it |
| P5 | same | P5: FAILED `(3429968, 54471984)`; HEAD's test passed it |
| P6 | same | P6, P6-whole, P6-module: each FAILED; HEAD's test passed each |
| P7 | same | 17 faults, the eight methods on a prefix and nine whole or bounded forms (with `rindex`): each FAILED; HEAD's test passed 14 of the 17 |
| D13, D15 | same | D13 FAILED `(13410268, 218863484)`; D15 FAILED `(611562, 8292666)` |
| Fixed code | same | `(149468, 700284)`, 4.69 times for four times the blocks, under the 6 times bound |
| (a) | `test_rules_broken_on_one_view_drop_their_keys_together__ING_204__CFG_103` | red at HEAD: `assert [(200, 'user')...] == [(60, 'default')...]`, so the minimum of 200 was kept |
| (b) | the FB-U14b tests in `tests/config/test_keys_ingest.py` and `tests/config/test_corpus_layer.py`, unchanged | pass on the fixed code (63 passed in the two files); M1p and M2p below show they still guard the repeat |
| (c) | `test_load_results_do_not_depend_on_the_rules_order__ING_204__CFG_103` | red at HEAD: the forward and reverse results differ, for example the user file `overlap_tokens = 40`, `min_tokens = 380` |
| (c), validators | `test_validators_of_one_pass_read_one_view__CFG_103` | red at HEAD: `({'t15.y': 6}, ...) == ({'t15.x': 6}, ...)`; the key kept depends on the layer's key order |
| (c), corpus write | `test_corpus_write_refused_whatever_the_rules_order__ING_204__CFG_103[False]` and `[True]` | red at HEAD on `[False]`: `Failed: DID NOT RAISE RagError` |

### What `drafts.py` applies to the text

Listed for P7 from `src/retrellysrag/ingest/drafts.py` at HEAD.

| Where | Operation on the text |
|---|---|
| `PlacementIndex.__init__` (built once) | `enumerate(text)`; `line_count(text)`, which is `not text`, `text.count("\n")` and `text.endswith("\n")` |
| `PlacementIndex._byte_counts` (built once, on first need) | `for ch in self.text`, then `ch.encode(self.encoding)` for each character |
| `placement_for`, `line_of`, `covered`, `holder`, `byte_at`, `_byte_of` | none: they read the index's lists, its array and the blocks |
| the chunking helpers (`_trimmed`, `_char_split`, `_word_split`, `_fragments`, `_overlap`, `_piece`, `split_oversize`, `pack`) | `text[i].isspace()`, slices `text[a:b]`, `_WORD.finditer(text, start, end)` (the module's one compiled pattern, `\S+`), `split_sentences(text[a:b])`. They do not take a `PlacementIndex` |

### How the test counts the text (U14-S1)

A slice of a `str` subclass is a plain `str`, and its scans call no method of the subclass. So
the test counts each slice where it is cut. A scan of a prefix always starts with a slice, or it
is a bounded call on the whole text (`count("\n", 0, offset)`). `re` reads the buffer and calls
no method, so it is counted where the module reaches it. No change to `drafts.py` was needed.

| Counter | What it counts | The fault only it sees (HEAD's test passed each) |
|---|---|---|
| `_CountingText.__getitem__` | a slice counts its own length, an index 1 | P4, P5, and the prefix forms of P7 |
| `_CountingText`'s scans (`_TEXT_SCANS`) | every public method of `str` except `maketrans`, and `in`, iteration, `str()`, `repr()`, `format`, `+`, `*`, `%` and the comparisons. Each counts the whole text's length, an upper bound for a bounded call | P7-rfind-bounded, P7-index-whole, P7-rindex-whole, P7-encode-whole, P7-in-whole, P7-split-whole |
| `_CountingRe`, in place of the module's name `re` | each function counts the length of each text passed to it; `compile` gives a `_CountingPattern` | P6-whole (`re.compile("\n").findall(self.text, 0, offset)`) |
| `_CountingPattern`, in place of each compiled pattern among the module's names (`_WORD`) | each call counts the length of each text passed to it | P6-module (`_WORD.findall(self.text, 0, offset)`) |
| `_CountingArray`, in place of the index's array of bytes before each character | as `_CountingList`; a copy out of it (`tolist`, `tobytes`) counts its length | A1 (`counts.tolist()[offset]`) |

The test builds the byte array (`index._byte_counts()`) before it swaps the index's containers,
so the array is counted. The swap of `re` and the patterns is made in a `monkeypatch.context()`,
and the test asserts that both names are restored afterwards. The docstring of `_CountingText`
names what the test cannot see: a method called unbound on `str` (`str.count(text, "\n")`), a C
function other than `re` that reads the buffer (`codecs`, `unicodedata`), and a pattern that
`drafts` reaches through another module's name.

### Files changed

| File | Change |
|---|---|
| `src/retrellysrag/config/userfile.py` | `parse_user_bytes`: each pass checks every validator and every rule on one view (a copy of the values the pass started with). It collects the keys of every broken check, then drops them together in key order. It repeats until a pass finds nothing broken. The docstring states this |
| `src/retrellysrag/config/resolver.py` | `ConfigSnapshot.with_corpus`: the same loop; `trial()` builds its view from a copy of the values. The docstring states this |
| `tests/config/test_keys_ingest.py` | Two tests and the helpers `_reverse_rules` and `_grid_results`; `KeyRegistry` imported |
| `tests/config/test_corpus_layer.py` | Two tests (one with two parameters) and the test-only registry `REG_PAIR_CHECKS` (keys `t15.x`, `t15.y`) |
| `tests/ingest/test_drafts.py` | `_CountingText` rewritten (slices and every scan), `_CountingRe`, `_CountingPattern` and `_CountingArray` added; `_counting_index` and `_placement_work` count through them |

No other `src/retrellysrag/config/` file changed, and `src/retrellysrag/ingest/drafts.py` did
not change.

### Corpus write path

| Step | Order dependence | Action |
|---|---|---|
| `check_corpus_write` (`config/corpus_layer.py`) | It checks the written key's validator, then the key's own `spec.rules` (not `registry.rules()`), on the effective values with the write applied, and raises on the first broken one. Whether it refuses does not depend on order. Only `detail.expected` names the first broken rule, in the key's own spec order, which is fixed | none |
| `_check_layer_after` (`storage/settings.py`) | It compares the keys that `with_corpus` ignores before and after the write. That set depended on the rules' order: stored rows `target_tokens = 600` and `overlap_tokens = 100` with a write of `min_tokens = 20` were accepted with the registered order and refused with the reverse | Fixed through `with_corpus` in `resolver.py`. The write is now refused in both orders, because the layer breaks both rules on one view, so the written minimum would be ignored at load (ING-204) |

The user write path (`ConfigService._check_result`) parses the would-be file with
`parse_user_bytes`, so it inherits the fix with no change.

### Red run (before any `src/` change)

The four new config test functions were first run in the shared tree on the unchanged loaders:
4 failed, 1 passed (`[True]` of the corpus write test). The validator test was then rewritten
before any `src/` change: its first form (`x` at most 10 alone) was dropped by the per-key
check against the defaults, so it could not show the order. All four were then run in a scratch
worktree at HEAD, with only the two config test files copied in (`PYTHONDONTWRITEBYTECODE=1
PYTHONPATH=<dir>/src:<dir> .venv/bin/python -m pytest -p no:randomly -p no:cacheprovider -n 0
-q --tb=line --rootdir=<dir> -c <dir>/pyproject.toml tests/config/test_keys_ingest.py
tests/config/test_corpus_layer.py`): 4 failed, 59 passed.

| Test | Failure at HEAD |
|---|---|
| `test_rules_broken_on_one_view_drop_their_keys_together__ING_204__CFG_103` | `assert [(200, 'user'...0, 'default')] == [(60, 'defaul...0, 'default')]` |
| `test_load_results_do_not_depend_on_the_rules_order__ING_204__CFG_103` | `assert [(((('ingest....id_value'))))] == []`: the first difference is the user file `overlap_tokens = 40`, `min_tokens = 380`, whose ignored keys are listed in another order |
| `test_validators_of_one_pass_read_one_view__CFG_103` | `assert ({'t15.y': 6}...) == ({'t15.x': 6}...)` |
| `test_corpus_write_refused_whatever_the_rules_order__ING_204__CFG_103[False]` | `Failed: DID NOT RAISE RagError` |

The U14-S1 change is to a test of code that is already linear, so its red run is the planted
faults: HEAD's version of the test passes P4, P5, P6 and 14 of the 17 P7 faults, and the new
version fails each of them.

### Planted faults

Every row ran in one scratch worktree (`git worktree add --detach <dir> HEAD`, a unique name
under the session scratchpad). HEAD's `tests/ingest/test_drafts.py` was copied in as
`test_drafts_head.py`, then the new test files were copied in. For the config rows, the fixed
`userfile.py` and `resolver.py` were copied in too. A helper script in the scratchpad refused
each edit unless `<dir>/.git` existed and the file resolved under `<dir>`. Each anchor had to
occur exactly once. The helper saved the file, applied the fault, ran pytest, restored the
file and checked the restore. The command was the one in "Red run" above, with the test files
of the row. The worktree was removed afterwards (`git worktree remove --force`). No file in the
shared tree was edited to plant a fault.

Drafts rows: tests `tests/ingest/test_drafts.py` (all 19) and HEAD's work test. The baseline
was 20 passed. "New" is the new `test_placement_work_grows_linearly__ING_200`, with its
`(small, large)` counts. Every other test of the file passed under every fault except
P7-index-whole in its first form (below).

| Row | Fault (one line of `drafts.py` unless stated) | New | HEAD's |
|---|---|---|---|
| P1 | `holder`: `found = [k for k in range(len(self._starts)) if self._starts[k] <= start and self._ends[k] > end - 1]` | FAILED `(611562, 8292666)` | FAILED |
| P2 | `line_of`: `return min(1 + sum(1 for n in self._newlines if n <= offset - 1), self._lines)` | FAILED `(1410720, 21092480)` | FAILED |
| P3 | `byte_at`, both edges (two lines): filter `range(len(self._starts))` | FAILED `(1073656, 15885048)` | FAILED |
| P4 | `line_of`: `return min(1 + self.text[:offset].count("\n"), self._lines)` | FAILED `(6695720, 108171880)` | passed |
| P5 | `_byte_of`: `return bs + len(self.text[:offset].encode(self.encoding)) - counts[cs] + step * before` | FAILED `(3429968, 54471984)` | passed |
| P6 | `line_of`: `return min(1 + len(re.findall("\n", self.text[:offset])), self._lines)` | FAILED `(13259120, 215724880)` | passed |
| P6-whole | `line_of`: `return min(1 + len(re.compile("\n").findall(self.text, 0, offset)), self._lines)` | FAILED `(13394720, 218788480)` | passed |
| P6-module | `line_of`: `... + 0 * len(_WORD.findall(self.text, 0, offset))` | FAILED `(13410268, 218863484)` | passed |
| P7-find-prefix | `line_of`: `... + self.text[:offset].find("\x00") + 1` | FAILED `(6711268, 108246884)` | passed |
| P7-rfind-prefix | `... + self.text[:offset].rfind("\x00") + 1` | FAILED `(6711268, 108246884)` | passed |
| P7-index-prefix | `... + (self.text[:offset] + "\x00").index("\x00") - offset` | FAILED `(6711268, 108246884)` | passed |
| P7-count-prefix | `... + self.text[:offset].count("\x00")` | FAILED `(6711268, 108246884)` | passed |
| P7-encode-prefix | `... + 0 * len(self.text[:offset].encode(self.encoding))` | FAILED `(6711268, 108246884)` | passed |
| P7-in-prefix | `... + ("\x00" in self.text[:offset])` | FAILED `(6711268, 108246884)` | passed |
| P7-splitlines-prefix | `return min(len((self.text[:offset] + "x").splitlines()), self._lines)` | FAILED `(6695720, 108171880)` | passed |
| P7-split-prefix | `return min(len(self.text[:offset].split("\n")), self._lines)` | FAILED `(6695720, 108171880)` | passed |
| P7-find-bounded | `... + self.text.find("\x00", 0, offset) + 1` | FAILED `(13410268, 218863484)` | FAILED |
| P7-rfind-bounded | `... + self.text.rfind("\x00", 0, offset) + 1` | FAILED `(13410268, 218863484)` | passed |
| P7-index-whole | `... + 0 * self.text.index("", 0, offset)` | FAILED `(13410268, 218863484)` | passed |
| P7-rindex-whole | `... + 0 * self.text.rindex("", 0, offset)` | FAILED `(13410268, 218863484)` | passed |
| P7-count-bounded | `return min(1 + self.text.count("\n", 0, offset), self._lines)` | FAILED `(13394720, 218788480)` | FAILED |
| P7-encode-whole | `... + 0 * len(self.text.encode(self.encoding))` | FAILED `(13410268, 218863484)` | passed |
| P7-in-whole | `... + ("\x00" in self.text)` | FAILED `(13410268, 218863484)` | passed |
| P7-splitlines-whole | `... + 0 * len(self.text.splitlines())` | FAILED `(13410268, 218863484)` | FAILED |
| P7-split-whole | `... + 0 * len(self.text.split("\x00"))` | FAILED `(13410268, 218863484)` | passed |
| A1 | `_byte_of`: `return bs + counts.tolist()[offset] - counts[cs] + step * before` | FAILED `(6779868, 109781884)` | passed |
| D13 | `placement_for`: `if line_count(index.text) == 0:` | FAILED `(13410268, 218863484)` | FAILED |
| D15 | `covered`: `found = [k for k in range(len(self._starts)) if self._starts[k] < end and self._ends[k] > start]` | FAILED `(611562, 8292666)` | FAILED |

`...` stands for the unchanged `return min(1 + bisect_right(self._newlines, offset - 1),
self._lines)`. P7-index-whole was first run as `0 * self.text.index("P")`. It failed the work
test with the same counts, but it also raised `ValueError` in seven other tests whose texts have
no "P". So the row above uses the form that keeps every placement. The P7 split of the eight
methods into prefix forms and whole or bounded forms covers both ways a scan can reach the text.

Config rows: tests `tests/config/test_keys_ingest.py` and `tests/config/test_corpus_layer.py`.
The baseline of the fixed code was 63 passed.

| Row | Fault | Result |
|---|---|---|
| N1 | `userfile.py`: `broken.update(present); break` (only the first broken rule of a pass is dropped) | 2 FAILED: (a), (c) |
| N2 | `resolver.py`: the same | 3 FAILED: (a), (c), the corpus write test `[False]` |
| N3 | `userfile.py`: `broken.add(key); break` (only the first broken validator of a pass) | 1 FAILED: `test_validators_of_one_pass_read_one_view__CFG_103` (`{'t15.y': 6}` against `{'t15.x': 6}`) |
| N4 | `resolver.py`: the same | 1 FAILED: the same test (`[0, 6]` against `[6, 0]`) |
| N5 | `userfile.py`: `for key in broken:` (set order instead of key order) | depends on the hash seed: with `PYTHONHASHSEED` 0 to 7, FAILED on 6 of 8 seeds (the validator test or (c)), passed on seeds 2 and 4 |
| N6 | `resolver.py`: the same | FAILED on 5 of 8 seeds, passed on seeds 2, 4 and 5 |
| M1p | `userfile.py`: `while True:` as `for _pass in range(1):` (one pass) | 4 FAILED: the FB-U14b user-file probe, grid, user write and `REG_CHAIN` tests |
| M2p | `resolver.py`: the same | 3 FAILED: the FB-U14b corpus-layer probe, grid and `REG_CHAIN` tests |

### Guards and branches added

| Guard or branch | Named failure | Test | Mutant it fails on |
|---|---|---|---|
| user loader: every rule of a pass is checked on one view, and the broken rules' keys are dropped together | U14-S2: the kept set depended on the rules' order | (a), (c) | N1 |
| corpus loader: the same | U14-S2 in the corpus layer and on the corpus write path | (a), (c), corpus write `[False]` | N2 |
| user loader: every validator of a pass is checked on one view | the kept key depended on the layer's key order | `test_validators_of_one_pass_read_one_view__CFG_103` | N3 |
| corpus loader: the same | same, corpus layer | same | N4 |
| keys of a pass dropped in key order | the order of the ignored keys and their notices depended on the order of the rules | (c), the validator test (exact tuples) | N5, N6 (seed-dependent, see above) |
| the repeat until a pass drops nothing (kept from FB-U14b) | U14-R1 | the FB-U14b tests | M1p, M2p |
| test: slices, scans, `re`, module patterns and the byte array are counted | U14-S1 | `test_placement_work_grows_linearly__ING_200` | P4 to P7, A1 (each passes HEAD's test) |

The view's copy of the values (`dict(values)`) is not load-bearing. No drop happens until every
check of the pass has run, so the copy only keeps the view fixed if a check is ever added after
the drops. It has no mutant.

### Other callers of the changed code

| Caller | Path | Test |
|---|---|---|
| `ConfigService._reload` (`load_user_file`) | every user-file load | (a) through `ConfigService`, (c), the FB-U14b tests |
| `ConfigService._apply_locked` and `_check_result` (`parse_user_bytes`) | user write, CFG-251 step 5 | `test_user_write_refused_when_a_dropped_key_breaks_another_rule__ING_204__CFG_103` and the config suite's write tests |
| `config/process.py` (`load_user_file`) | reads `parse_ok` and `data.home`, which no rule holds | config suite |
| `ConfigSnapshot.with_corpus` from `engine/jobkinds.py` | a corpus job's snapshot | (a) and (c) in the corpus layer |
| `CorpusSettings._layered` and `_check_layer_after` (`storage/settings.py`) | corpus `set` and `unset` | `test_corpus_write_refused_whatever_the_rules_order__ING_204__CFG_103`, the FB-U14b corpus write test, the unset tests of `test_corpus_layer.py` |

Does the fix move the failure to another case? A layer that breaks two rules on the values the
load read now loses the keys of both, even when dropping one rule's keys would have let the
other hold. That is ING-204's "when the effective values break it, the values of all three keys
from the highest layer that sets any of them are ignored", read on the values the load read.
So a few files keep fewer keys than before (case (a) keeps no minimum). A corpus write or unset
that the old order accepted can now be refused, as in the corpus write test. Every existing
test of the four suites passes.

### Commands run

| Command | Result |
|---|---|
| `uv run ruff check` on the five files | All checks passed |
| `uv run ruff format --check` on the five files | 5 files already formatted (after `ruff format` reflowed one test tuple) |
| `uv run pytest --suite config --suite pipeline --suite storage-core --suite interfaces` | 2258 passed |
| `uv run --isolated --python 3.12 pytest tests/config tests/ingest/test_drafts.py` | 259 passed |
| `uv run pytest -n 0 --durations=5` on the three changed test files | 82 passed. The slowest are the grid test at 0.49 s, the order test at 0.44 s and the work test at 0.13 s, so no marker is needed |
| `uv run pytest tests/docs/test_publishable.py` | 167 passed |

Other agents were working in the same tree (`ingest/sniff.py`, `tests/ingest/test_discover.py`
and others were modified), so the whole tree and the serial pass were not run.

### Deviations and assumptions

1. **Validators read one view too.** The audit names the cross-key rules. FB-U14b already keeps
   owners' validators in the loop, since CFG-103 counts them as owners' rules over other keys.
   A validator drop made mid-pass changed the view the later validators read, so the kept key
   depended on the layer's key order (the validator test, red at HEAD). Each pass now checks
   the validators on the same view as the rules, and drops a validator's own key only, as
   before.
2. **The order of the notices.** Within one pass, the dropped keys are listed in key order.
   A key dropped in a later pass is listed after the keys of the earlier passes. So the ignored
   list, and the notice order, are the same whatever the rules' order. Test (c) compares the
   exact tuples.
3. **How (c) reverses the order.** It monkeypatches `KeyRegistry.rules` at class level to
   return the list reversed, so both loaders and the corpus write path see the reverse order.
   The test asserts that the order was reversed, and that it is restored afterwards.
4. **The count's convention.** A whole-text method counts the text's length even when it is
   bounded or ends early (`index("", 0, offset)`). The count is an upper bound, and no fixed
   placement code calls one. The fixed code's count fell from 154,556 to 149,468 for 400 blocks:
   the lazy byte array is now built before counting starts, and it is linear either way. A
   fault that rebuilds it on every call is still counted, through the text's iteration.
5. **The test calls `index._byte_counts()`**, a private method, to build the array before the
   swap. The test already swaps the index's private containers (`vars(index)`).

### CH rows proposed

None: no plan, spec or kickoff text changed.

### Not completed

Nothing in the round is left. N5 and N6 depend on the hash seed, because the mutant's own
order does. No deterministic one-line mutant of the key-order drop was found.
