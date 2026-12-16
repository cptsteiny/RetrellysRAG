# M1 P2 U14 review: chunk drafts, packing helpers and the sentence splitter

| | |
|---|---|
| Unit | U14 of `docs/plans/2026-12-10-m1-p2-ingestion.md`: Task 35 (commit 52ae5b5); the four files are unchanged at the time of writing |
| Report | `docs/plans/reports/m1-p2-task-35.md` |
| Requirements | ING-200, ING-201, ING-202, ING-203, ING-207, ING-172, ING-243, ING-095, ING-242, DAT-010, DAT-104, MST-062, D-106, D-112; spec 03 section 11 steps 5, 6, 7 and 10; spec 01 section 2.3; plan choice 8 |
| Result | 0 blocker, 2 must-fix (major), 6 should-fix (major or minor), 3 minor; the report's three spec questions are answered in the last section |

Probes ran on macOS with Python 3.13: eleven probe tests under `tests/_review_u14/` (deleted
afterwards), a 3,000-case fuzz of `split_oversize` and `pack`, and one scratch worktree at HEAD
for twelve planted faults (removed afterwards). The planted-fault harness was checked with the
report's D1 first (caught), so the survivors below are real. No project file was changed.

## U14-F1: the splitter's stop pattern backtracks quadratically, so a long run of stops stalls the ingest job

| Field | Content |
|---|---|
| ID | U14-F1 |
| Severity | major (must-fix) |
| Status | confirmed |
| Requirement | ING-200 (chunking runs for every document and is deterministic), spec 03 section 11 step 6; TIR-150 reuses this splitter on every indexed chunk; spec 15's stance that document content cannot stall the system |
| Where | `src/retrellysrag/ingest/sentences.py:58` (`_END = ([.!?]+)[closers]*(\s+)`) |
| Scenario | A text with a long run of `.`, `!` or `?` not followed by whitespace (dot leaders without spaces, a corrupted or crafted document). `finditer` starts a match at every position of the run, `[.!?]+` takes the rest of the run, `\s+` fails, and the engine backtracks over every shorter length: O(n²) per run. Chunking runs in the parent process, outside the parse child's time limit, so a 40,000-character run (10,000 `chars4` tokens, an oversize atom) holds the job for seconds and 1 MB holds it for hours |
| Evidence | Probe: `split_sentences("." * n + "x")` took 0.14 s for 5,000, 2.31 s for 20,000 and 8.58 s for 40,000 characters (four times the input, about 3.7 to 16 times the time). The same pattern with a lookbehind, `(?<![.!?])([.!?]+)...`, took 0.001 s on 40,000 and gave the same spans on a mixed sample text |
| Suggested fix | Start a stop run only at its first character (`(?<![.!?])` before the group), so each run is tried once. Exit test: `test_long_stop_run_is_linear__ING_200` splits `"." * 200_000 + "x"` and the same with `!` and `?` well under 1 s (counting no wall clock below 1 s: compare against a 10x longer input with a generous ratio, or mark it `serial`); it fails on the current pattern |

## U14-F2: an atom of exactly the hard maximum, a run of two packs, and the boundary of every size rule are untested

| Field | Content |
|---|---|
| ID | U14-F2 |
| Severity | major (must-fix; D-112) |
| Status | confirmed |
| Requirement | ING-202 and spec 03 section 11 step 5 ("while the total stays at or below the target"), step 6 ("an atom above the hard maximum"), step 7 ("below the minimum", "within the hard maximum"); D-112 |
| Where | `src/retrellysrag/ingest/drafts.py:378`, `:392`, `:399`, `:402`; `tests/ingest/test_drafts.py::test_packing_fills_to_target_never_past_maximum__ING_202` |
| Scenario | Each of these one-line faults changes chunk boundaries, and so chunk ids, on ordinary documents, and every test still passes: (a) `joined <= target` to `< target`: a pack that would land exactly on the target is closed one unit early; (b) `n > maximum` to `>=`: an atom of exactly the maximum is split into pieces; (c) `len(packs) >= 2` to `> 2`: a run of exactly two packs never merges its small tail (the common case of one full paragraph group and a short last paragraph); (d) the tail `< minimum` to `<=`; (e) the merge `<= maximum` to `<` |
| Evidence | Scratch worktree at HEAD, `pytest -p no:randomly -n 0 -q -x tests/ingest/test_drafts.py tests/ingest/test_sentences.py` per fault: all five SURVIVED (30 passed). A probe shows the correct behaviour of (c): units of 9 and 2 words with minimum 4 give one pack `(0, 1, 11)`. The packing test's sums never hit a bound exactly (4 + 5 = 9 against a target of 10; no unit of 16; merged totals of 11 and 17) |
| Suggested fix | Add exact-boundary cases to the packing test: units summing to exactly the target join; a splittable unit of exactly the maximum stays whole; a two-pack run `[9, 2]` merges; a tail of exactly the minimum stays; a merge landing exactly on the maximum happens. Exit test: the five faults above, run in a scratch worktree, each fail it; record them in the report's table |

## U14-F3: the document's detected language changes chunk boundaries in sections that were not edited

| Field | Content |
|---|---|
| ID | U14-F3 |
| Severity | major (should-fix; brings a spec conflict to the coordinator) |
| Status | confirmed (helper behaviour); the cross-section effect follows from ING-172 by exact reasoning |
| Requirement | ING-201 ("Boundaries depend only on a section's content, not its position in the document. Editing one section changes chunk identifiers in that section only"), ING-172 ("Language is detected ... on the first 5,000 characters ... The language selects the sentence splitter rules"), MST-062, D-106 |
| Where | `src/retrellysrag/ingest/drafts.py:295` (`split_sentences(..., language=language)`), `src/retrellysrag/ingest/sentences.py:64-68` (`_abbreviations` adds the `de` or `fr` list) |
| Scenario | A German document whose first section is short (under 200 characters, so ING-172 gives `null`). An oversize paragraph in section 5 holds `Nr. Fünf`: with no language it splits after `Nr.`. The author adds text to section 1; detection now returns `de`; the `de` list keeps `Nr.` inside the sentence, section 5's pieces change, and so do their chunk ids, though section 5 was not touched. The same happens when an edit in the first 5,000 characters flips `de` to `en` or crosses the 0.5 probability line |
| Evidence | Probe: `split_oversize("Siehe Nr. Fünf dort und hier. Das ist gut und wahr.", ...)` with target 4 and maximum 6 gave `['Siehe Nr.', 'Fünf dort und hier.', 'Das ist gut und wahr.']` for `en` and `['Siehe Nr. Fünf dort und hier.', 'Das ist gut und wahr.']` for `de`. A planted fault that passes `language=None` in `_fragments` SURVIVED every test, so nothing checks that the language reaches the splitter either |
| Suggested fix | The two requirements conflict, so the coordinator decides: (1) one language-independent abbreviation list (the union, so `de` and `fr` entries apply everywhere), dropping `language` from the chunker's splitter, with ING-172's "selects the splitter rules" reworded to TIR-150's use only; or (2) keep ING-172 and add to ING-201 that a change of detected language may move oversize boundaries anywhere. Option 1 is recommended: identity stability is the stronger rule (MST-062). Exit test for option 1: `test_oversize_split_independent_of_language__ING_201`, the probe above giving equal pieces for `None`, `en` and `de`; for option 2, a test that the language reaches `split_oversize` (the `language=None` fault fails it) |

## U14-F4: `placement_for` loses the symbol and byte range of a code chunk inside nested blocks, and gives no byte range for a piece

| Field | Content |
|---|---|
| ID | U14-F4 |
| Severity | major (should-fix; hand-off to Task 22) |
| Status | confirmed |
| Requirement | ING-242 ("Each code chunk records ... line range, byte range, `symbol_path`"), DAT-103, spec 03 section 12 step 7; plan Task 22 ("the child returns one block per syntax-tree unit with its nesting") |
| Where | `src/retrellysrag/ingest/drafts.py:430-441` (`_covered` takes every overlapping block), `:478-482` (`whole` compares the first and last covered block), `:492` (`symbol_path=_one(...)`) |
| Scenario | Task 22's blocks nest: a class block `A` covers its method block `A.f` (the supplied-text path of `assemble` accepts overlapping blocks). A chunk that is exactly the method covers both blocks; `_one({"A", "A.f"})` is `None`, `covered[0]` is the class, so `whole` is false and the byte range is `None`. The method's chunk is stored with no symbol path and no byte range. A piece of a split statement (step 6) or an ING-243 fallback pack over a one-block file also gets no byte range, which ING-242 requires for every code chunk; the extracted text has `\r\n` folded and the BOM gone, so the byte range cannot be derived from `assembled.text` afterwards |
| Evidence | Probe: a supplied text `class A:\n    def f(self):\n        pass\n` with blocks `A` (whole) and `A.f` (nested); `placement_for` over the method span printed `None None None` for `symbol_path`, `byte_start`, `byte_end` |
| Suggested fix | Take the innermost block holding the span for `symbol_path`, its `native` and its byte range (the shortest covering block), and state in the docstring that a code chunker sets the byte range of a partial span itself (Task 22 maps characters to bytes in the original encoding). Exit test: the probe as a test asserting `("A.f", start, end)`; it fails on the current `_one` |

## U14-F5: `placement_for` is quadratic in the document's size

| Field | Content |
|---|---|
| ID | U14-F5 |
| Severity | major (should-fix) |
| Status | confirmed |
| Requirement | ING-200 (chunking runs for every document), spec 03 section 19 (ingestion throughput set by the parser rates, not by chunking); CPU-only baseline (CLAUDE.md rule 6) |
| Where | `src/retrellysrag/ingest/drafts.py:424-427` (`_line_of` calls `line_count(text)`, a full scan, on every call), `:468` (a third scan), `:430-441` (`_covered` walks every block per chunk), `:419` (`_newlines` cached for two texts only) |
| Scenario | Each placement scans the whole text three times and every block once, so a version of n blocks and about n chunks costs O(n x text). A 2 MB extracted text (a long book) spends 15 s in placements on a fast laptop, a 10 MB text minutes, all in the parent process. The `lru_cache` also keeps the last two documents' texts and their newline tuples in memory for the life of the server |
| Evidence | Probe: placements for every block of 2,000 paragraph blocks took 0.95 s, of 8,000 blocks 14.8 s (four times the input, 15.5 times the time) |
| Suggested fix | Build a per-version index once (newline offsets, `line_count`, block starts sorted for `bisect`) and pass it, or attach it to `Assembled`; drop the module-level cache. Exit test: placements for 8,000 blocks against 2,000 blocks grow by less than 6 times (ratio, no wall-clock bound), and a planted fault restoring the per-call `line_count` fails it |

## U14-F6: chunk settings the configuration accepts make every document fail

| Field | Content |
|---|---|
| ID | U14-F6 |
| Severity | major (should-fix; a spec rule for the coordinator) |
| Status | confirmed (exact reasoning) |
| Requirement | CFG-102, CFG-103 (cross-key rules are the owner's: spec 03), choice 15 (a `ValueError` is a per-document failure) |
| Where | `src/retrellysrag/ingest/drafts.py:96-109` (`ChunkSettings.__post_init__`); `src/retrellysrag/config/keys_ingest.py:278-281` (`target_tokens`, `max_tokens`, `min_tokens` are counts with minimum 0 and no cross-key rule but overlap's), `:248` (`wide_columns` minimum 0) |
| Scenario | A user sets `ingest.chunk.target_tokens = 600` for a long-context embedder and leaves `max_tokens` at 512. The registry accepts it; `ChunkSettings` raises `ValueError("the chunk maximum must be at least the target")` for every document, so every document of every run dead-letters as an internal fault and nothing names the setting. The same holds for `min_tokens` above the target, `target_tokens = 0` (overlap 0 passes the 10 % rule) and `wide_columns = 0` |
| Evidence | Read: the four keys are `_count(...)` (minimum 0) and only `OVERLAP_RULE` relates keys; the guards in `ChunkSettings` refuse each case (the report's D18 to D22 show the guards fire) |
| Suggested fix | Add spec 03 cross-key rules (target at least 1, `min_tokens <= target_tokens <= max_tokens`, `wide_columns` at least 1) registered as `CrossKeyRule`s under CFG-103, with a `CH` row; keep `ChunkSettings`'s guards as a bug check. Exit test: a corpus-layer write of target 600 with maximum 512 is refused with `CFG_VALUE_INVALID`, and at load the pair falls back to the layer below (CFG-103) |

## U14-F7: `pysbd` is accepted and silently served by the built-in splitter, so `chunker_version` would name a splitter that did not run

| Field | Content |
|---|---|
| ID | U14-F7 |
| Severity | minor (should-fix before Task 24) |
| Status | confirmed |
| Requirement | ING-207 ("the hex hashing the effective chunk settings ... Any algorithm change in this section raises the number"), ING-045, spec 03 section 11 step 6 ("`pysbd` when that extra is installed and chosen"), spec 16 (the `[sentences]` extra is M7), ING-132 (a missing extra adds a notice) |
| Where | `src/retrellysrag/ingest/drafts.py:78`, `:292-295` |
| Scenario | A corpus sets `sentence_splitter = pysbd` in M1. Task 24 hashes `ChunkSettings.splitter = "pysbd"` into `chunker_version`, but the built-in rules cut the chunks. When M7 ships the extra, boundaries change with no change of `chunker_version` or the processing fingerprint, so ING-045 never flags the old versions `stale_processing`, and a corpus holds two splitters' chunks under one version. (The report's question 2 has the direction reversed: hashing the setting means the version does not change when the extra arrives) |
| Evidence | `_fragments` ignores `settings.splitter`; `ChunkSettings(splitter="pysbd")` is accepted (the report's own test builds one) |
| Suggested fix | `ChunkSettings` holds the effective splitter: whoever builds it (Task 24 or 27) resolves `pysbd` to `builtin` while the extra is absent and adds ING-132's missing-extra notice. Exit test in Task 24: `chunker_version` for `pysbd` without the extra equals the one for `builtin`, and the outcome carries the notice |

## U14-F8: placement keeps only the first block's `native`, so per-block flags (`hidden_text_dropped`, `low_ocr_confidence`) are lost, and `native_of` drops a tuple of flags

| Field | Content |
|---|---|
| ID | U14-F8 |
| Severity | minor (should-fix before Tasks 17, 19 and 27) |
| Status | confirmed (helper behaviour); how parsers will mark drop places is not designed yet |
| Requirement | ING-095 ("A chunk is affected when its span holds the place where content was dropped; affected chunks carry `native.flags = ["hidden_text_dropped"]`"), ING-152, ING-202 |
| Where | `src/retrellysrag/ingest/drafts.py:495` (`native=dict(covered[0].native)`), `:539` (`kept = list(earlier) if isinstance(earlier, list) else []`) |
| Scenario | The block model has no field for a drop place, so a parser can only put `flags` in a block's `native`. A chunk over blocks 1 to 3 whose block 2 dropped a hidden run carries no flag, because only block 1's `native` is kept. Separately, a block `native` whose `flags` is a tuple (the in-process `InlineParseRunner` keeps Python types) loses those flags as soon as a draft flag such as `oversize` is merged |
| Evidence | Probes: two paragraph blocks, the second with `native={"flags": ["hidden_text_dropped"]}`; `placement_for` over both gave `native == {}`. `native_of` on a placement with `{"flags": ("low_ocr_confidence",)}` and draft flag `oversize` gave `{'flags': ['oversize']}` |
| Suggested fix | Union the `flags` of every covered block into the placement (`native` otherwise from the first block), accept any sequence in `native_of`, and record in the plan where Tasks 17 and 19 put the drop place. Exit test: the two probes as tests, expecting `hidden_text_dropped` and both flags |

## U14-F9: the splitter's own rules swallow common sentence ends

| Field | Content |
|---|---|
| ID | U14-F9 |
| Severity | minor |
| Status | confirmed |
| Requirement | spec 03 section 11 step 6 ("the built-in rule-based splitter with an abbreviation list"); the rules beyond the list are the task's (report deviation 11) |
| Where | `src/retrellysrag/ingest/sentences.py:60` (`_DOTTED` matches digits through `\w`), `:85` (any single letter is an initial) |
| Scenario | `The value is 3.5. Then we stop.`, `See section 4.2.1. Then go.`, `Take vitamin C. Then rest.` and `So do I. Then we left.` are each one sentence: `3.5` and `4.2.1` match the dotted-abbreviation pattern and `C` and `I` count as initials. An oversize atom with these falls through to fewer, longer fragments, and more often to the word split, which overlap never repeats |
| Evidence | Probe output: each of the four texts returned a single span |
| Suggested fix | Restrict `_DOTTED` to letters (`[^\W\d_]`) and exempt `I` (and a single capital followed by a capitalised common word is a judgement call: leave it). Exit test: the first three texts split in two; the planted fault restoring `\w` fails it |

## U14-F10: the overlap's whole-sentence rule and the merged pack's `split` flag are untested beyond one shape

| Field | Content |
|---|---|
| ID | U14-F10 |
| Severity | minor (D-112) |
| Status | confirmed |
| Requirement | spec 03 section 11 step 6 ("whole sentences ... repeat"), ING-200 |
| Where | `src/retrellysrag/ingest/drafts.py:321` (`if not candidate[0].sentence`), `:410` (`split=before.split or tail.split`), `:487` (`page_end=max(...)`) |
| Scenario | Faults that SURVIVED: `candidate[0]` to `candidate[-1]` (a word group followed by a sentence may then repeat as overlap); the merged pack's `split` forced to `False` (a caller rebuilding a pack's span from its units would then use the unit's start, not the piece's); `page_end` from the last covered block instead of the maximum |
| Evidence | Scratch worktree, same command as U14-F2: all three SURVIVED (30 passed) |
| Suggested fix | Add an overlap case where a piece ends with a word-split group then a whole sentence, a tail merge after a split piece asserting `split`, and blocks whose page ranges are not in order. Exit test: the three faults fail |

## U14-F11: two schema mismatches the hand-off must settle (line of an empty text, region page size)

| Field | Content |
|---|---|
| ID | U14-F11 |
| Severity | minor (decide before Task 27) |
| Status | confirmed |
| Requirement | DAT-104 (the empty text has `line_count` 0), ING-150 (a figure chunk of empty text), spec 01 section 2.3 (`line_start`, `line_end` integer; region `page_width`, `page_height` number), plan Task 27's `test_line_count_cases_through_ingestion__DAT_104` (`""`, a figure-only document) |
| Where | `src/retrellysrag/ingest/drafts.py:118-121` (`PlacementDraft.line_start: int | None`); `src/retrellysrag/storage/migrations/corpus/0001_base.sql:208-209` (`line_start`, `line_end` `NOT NULL`), `:241-242` (`page_width`, `page_height` `NOT NULL`); `src/retrellysrag/ingest/blocks.py:69-70` (`Region.page_width` optional) |
| Scenario | A figure-only document's chunk has `line_start = None`, which the `chunk_placements` insert refuses; the draft test builds `ChunkPlacement` with line 1 only, so it never sees this. A region with no page size (a parser that omits it) cannot be written to `chunk_regions` |
| Evidence | Read; the report raises the first as its question 3 |
| Suggested fix | Answer in spec 01 (a `CH` row): recommended, a chunk of an empty text stores line 1 to 1 (spec 01's lines are 1-based, and the empty text's only position is line 1), set in `placement_for`; a region with no page size is dropped from the chunk with a count, or the block model makes the size required. Exit test: Task 27's `""` case commits the figure chunk and reads back the chosen lines |

## Answers to the report's spec questions and the deviation

1. **Step 7, "a final chunk".** The per-run reading merges more than the spec's text: in a
   section `[P1, P2 small] [table] [P3]`, `pack` merges P2 into P1, while the spec's final chunk
   of the section is P3. Neither reading breaks ING-201 (the decision is local to the run), and
   the per-run reading avoids small chunks before every special unit, so it is the better rule;
   but it is a spec change, not a reading. Recommended: word step 7 as "the last text chunk
   before a special unit or the section's end" with a `CH` row, before Task 24 writes its
   fixtures. Its boundaries are U14-F2's untested (c) to (e).
2. **`pysbd` chosen but absent.** See U14-F7: the effective value is `builtin`, and the
   report's direction is reversed.
3. **Line of an empty text.** See U14-F11.
4. **Emit helpers in `drafts.py`** (`occurrences`, `links`, `native_of`, `placement_for`).
   Consistent with choice 8 ("Every chunk gets the same identity rule (MST-062, D-106)") and
   with the plan's file ownership: Task 22's `chunk_code` returns drafts that never pass
   through Task 24's `chunk`, so one `occurrences` is the only way the code, table and text
   paths share D-106's count. The cost is that the D-106 test the plan maps to Task 24
   (`test_occurrence_counts_within_heading_path__ING_201`) can only call `occurrences`
   directly; Task 27's hand-off test should check that `build_commit`'s chunk ids use it
   (same text under two headings gives two occurrence-0 ids through the whole hand-off).

## Checked and found sound

- `occurrences` keys on text and heading path only (D-106; the report's D24 fault is caught);
  `links` matches step 10's parent rule for sections and row groups.
- No helper reads anything outside the span it is given except U14-F3's language: `pack`,
  `split_oversize` and `split_sentences` slice and count only their own run, so moving a
  section leaves its boundaries unchanged.
- `split_oversize`: a 3,000-case fuzz (random sentences, abbreviations, CJK stops, 30-character
  words, blank lines; random target, maximum and overlap) found no piece above the maximum
  without the `oversize` flag, no piece whose `token_count` differs from a count of its span,
  no untrimmed edge, no uncovered non-space character, no piece that does not advance both
  edges past the one before, and no overlap above `overlap` tokens. Overlap never repeats a
  whole piece (`range(1, len(previous))`). The character cut's binary search starts at the
  whole remaining span; with a counter whose cost grows with the text it is quadratic in one
  very long word (1 MB took 4.4 s with a linear fake), which a gallop from `target` characters
  would cure; not raised as a finding, as `chars4` is cheap and the real tokenizer's cost was
  not measured (rule 8).
- Offsets are Python code points throughout; every piece and draft slices back to its text
  (`ChunkDraft`'s DAT-010 guard).
- `ChunkDraft` and `PlacementDraft` carry every column of `chunks`, `chunk_placements` and
  `chunk_regions` that is not an identity, order, link or sequence number, apart from
  U14-F11's two nullability gaps.
- The report's planted-fault table: D1 re-run and caught; the splitter's 13 faults and the
  draft faults are consistent with the tests read. Tests are fast, unmarked correctly, and hold
  no process-wide state (the `lru_cache` is a memo only; see U14-F5 for its retention).
- Splitter determinism: cuts are a set sorted before use; no model, no locale.

## Audit

| Finding | Outcome |
|---|---|
| U14-F1 | Fix now, in FB-U14 (must-fix: a crafted document stalls the job in the parent) |
| U14-F2 | Fix now, in FB-U14 (D-112) |
| U14-F3 | Brought to the owner, who chose one rule set for every language; spec 03 ING-172 and step 6 changed (CH-097); code in FB-U14 |
| U14-F4, F5, F8, F9, F10 | Fix now, in FB-U14 |
| U14-F6 | Spec clarification: target and `wide_columns` at least 1, cross-key rule `min_tokens` ≤ `target_tokens` ≤ `max_tokens` under CFG-103 (CH-097); code in FB-U14 |
| U14-F7 | Spec clarification: `pysbd` while its extra is absent runs and hashes `builtin`, with ING-132's notice (CH-097); the resolving helper in FB-U14, its use in Task 24 |
| U14-F11 | To Task 27, noted in the kickoff: a chunk with no line stores line 1 to 1; a region with no page size is settled there against the regions table |
| Step 7 | The per-run reading is the rule; spec 03 step 7 reworded (CH-097) |

## Re-review of FB-U14

| | |
|---|---|
| Fix under review | commit 66ec0a1 (FB-U14); the plan's interface block for `drafts.py` (CH-102); spec 03 ING-172, ING-204, section 11 steps 6 and 7 (CH-097, CH-100) |
| Result | 0 blocker, 2 major, 0 minor. U14-F1 to U14-F5 and U14-F7 to U14-F10 are fixed; U14-F6 is fixed for each layer alone but not across the two rules that now share `target_tokens` (U14-R1); U14-F5's code is linear, but its test misses quadratic forms that read the index's own lists (U14-R2) |

Method: macOS, Python 3.13. Probe tests under `tests/_review_u14r/` (deleted afterwards), a
timing sweep of the splitter over 17 input shapes at 20,000 and 80,000 characters, and planted
faults in a scratch worktree at HEAD (removed afterwards). A process note for the coordinator:
the scratch worktree vanished between two calls, so one batch of six planted faults (H3, H7,
D5, D11, S1, S3 below) was applied to the shared tree's `ingest/drafts.py` and
`ingest/sentences.py` for about a minute before it was seen and reverted by the exact inverse
edits; both files were then checked identical to 66ec0a1 (`git diff 66ec0a1 -- <both files>`
empty) and the three suites passed (79 passed). A test run by another agent in that minute
against those two files may have seen the faults.

### U14-R1: a layer dropped by the size rule is never checked again against the overlap rule, so the F6 failure (every document fails) still happens

| Field | Content |
|---|---|
| ID | U14-R1 |
| Severity | major |
| Status | confirmed |
| Requirement | ING-204 ("if the values still break the rule, the same is done with the next layer down"), CFG-103 (the overlap rule, at most 10 % of `target_tokens`), U14-F6, choice 15 |
| Where | `src/retrellysrag/config/userfile.py:146-151` and `src/retrellysrag/config/resolver.py:114-119` (each walks `registry.rules()` once, in registration order: `OVERLAP_RULE` before `CHUNK_SIZE_RULE`); `src/retrellysrag/config/keys_ingest.py:298` (the target key now carries both rules) |
| Scenario | The two loops check each rule once. When `CHUNK_SIZE_RULE` drops a layer's `target_tokens`, the effective target falls to the layer below, and `OVERLAP_RULE`, already passed on the old target, is not checked again. (1) A user file with `target_tokens = 600`, `overlap_tokens = 55`: the size rule drops the target (600 > 512), the overlap of 55 stays against the default target of 350 (above 10 %, no notice). (2) The user layer sets `target_tokens = 20`, `min_tokens = 10` (valid); a corpus layer sets `target_tokens = 1000`, `overlap_tokens = 100` (valid 10 %). The size rule drops the corpus target; the effective values are target 20, overlap 100; `ChunkSettings` raises `ValueError("the chunk overlap must be at least 0 and below the target")` for every document of the corpus, the exact failure U14-F6 was to close, and no notice names `overlap_tokens`. New with FB-U14: before it, one rule held the target, so no drop could move it under another rule |
| Evidence | Probes: case (1) through `parse_user_bytes` gave `(target, overlap) = (350, 55)`, and the same two keys in a corpus layer over an empty user file gave `(350, 55)` with only `target_tokens` ignored; case (2) gave `[20, 512, 10, 100]` for target, maximum, minimum, overlap, and `ChunkSettings(...)` raised the `ValueError` above |
| Suggested fix | In both loops, repeat the pass over `registry.rules()` until a pass drops nothing (each pass drops at least one key, so it ends), so a drop under one rule is checked against every rule; state it in CFG-103's loader docstrings. Exit test (config suite): the two cases above as tests: case (1) ignores the user `overlap_tokens` too (effective overlap 0, a `CFG_KEY_IGNORED` row for it), case (2) ignores the corpus `overlap_tokens` (effective overlap from the user layer or default) and the effective values build a `ChunkSettings`; both fail on the single pass |

### U14-R2: the placement work-count test misses quadratic forms that read the index's own lists

| Field | Content |
|---|---|
| ID | U14-R2 |
| Severity | major (D-112) |
| Status | confirmed |
| Requirement | U14-F5's exit test ("a planted fault restoring the per-call `line_count` fails it"), ING-200, spec 03 section 19; D-112 |
| Where | `tests/ingest/test_drafts.py:676-736` (`_CountingText` counts `count`, `__iter__`, `find`, `splitlines` of the text; `_CountingBlock` counts block field reads; nothing counts reads of `PlacementIndex._starts`, `_ends`, `_newlines`, `_order` or the tree) |
| Scenario | Three one-line faults make every placement scan all blocks or all line breaks, so a version's placements are O(n²) again, and the test passes on each: P1 `holder` as `[k for k in range(len(self._starts)) if self._starts[k] <= start and self._ends[k] > end - 1]`; P2 `line_of` as `1 + sum(1 for n in self._newlines if n <= offset - 1)`; P3 `byte_at` filtering `range(len(self._starts))` the same way for both edges. The fixed code's linearity rests on these three lookups, and the report's D13 and D15 only cover the two forms the old code had |
| Evidence | Scratch worktree at HEAD, `pytest -p no:randomly -n 0 -q tests/ingest/test_drafts.py -k "work_grows or placement ..."`: P1 5 passed, P2 5 passed, P3 6 passed. P1 timed over every block's placement: 0.095 s for 2,000 blocks, 1.30 s for 8,000, 20.1 s for 32,000 (the fixed code: 0.017, 0.078, 0.353 s) |
| Suggested fix | Count the index's work, not only the text's and the blocks': after building the index, the test swaps `_starts`, `_ends`, `_newlines`, `_order` and `_tree` for list subclasses that count `__getitem__`, `__iter__` and `__len__`-driven loops (or spies on `bisect`), and adds those counts to the total. Exit test: P1, P2 and P3 each fail `test_placement_work_grows_linearly__ING_200`, and D13 and D15 still do; record the five in the report |

### Checked and found sound

| Item | What was checked |
|---|---|
| U14-F1, linearity | The lookbehind starts each stop run once. Every pattern of `sentences.py` and `drafts.py` was timed at 20,000 and 80,000 characters on 17 shapes: runs of spaces, of capitals (`AAA...A. B`), of `A. ` initials, of `1.` digits with dots, `a.` dotted words ending in a digit, a stop then 80,000 closers, mixed `.)"!]?` runs, `\n ` and `\n \t` runs (the blank-line pattern), CJK stops and closers, `... ` runs, `x. y ` (lower-case continuation), `C. The ` (the opener lookup), a 80,000-character word after `C. `, and 80,000 openers before `a. B`. Every ratio for four times the input was 3.1 to 4.1. `_word_before` and `_NEXT_WORD` read disjoint words per match, and `_DOTTED.fullmatch` backtracks one step per repeat |
| U14-F1, planted fault | S1 (lookbehind removed) fails the four stop-run shapes of `test_long_stop_runs_split_in_linear_time__ING_200` (4 failed, 34 s). The other four shapes guard patterns that were already linear; they cost nothing |
| 2.0 s bounds | Not under 1 s, so no `serial` marker is owed; the linear code runs each shape in milliseconds (no `slow` marker owed); the quadratic form took about 8.4 s per shape here, so a runner four times faster still fails it. Within `.claude/rules/testing.md` |
| U14-F2, F10 | H3 (`len(packs) > 2`) fails `test_packing_bounds_are_inclusive__ING_202`; H7 (merged `split=False`) and the bound tests fail as the report says |
| U14-F3 | No `language` on `split_sentences`, `split_oversize` or `pack`; one list; the probe gives the same pieces whatever the document's language. No caller in `src/` or `tests/` passes `language` to them; the plan's interface block matches (CH-102) |
| U14-F4 | D5 (outermost holder) fails `test_code_placement_in_nested_blocks__ING_242[True]`; the holder and byte mapping read sound for nested blocks |
| U14-F5, code | `PlacementIndex` is built once, the max-end tree reports only overlapping blocks, no module cache is left; placements grow 4.5 times for four times the blocks |
| U14-F7 | `effective_splitter` and the runnable check in `ChunkSettings`; the kickoff carries the hand-off to Task 24 and the missing notice code to Task 27 |
| U14-F8 | D11 (flags from the base block only) fails `test_flags_are_the_union_of_covered_blocks__ING_095__ING_202` |
| U14-F9 against ING-201 | The opener rule reads only the word after the stop, inside the text passed to `split_sentences`, which `_fragments` cuts to the unit's own span; a boundary therefore depends only on the unit's content, the same kind of dependence as the existing lower-case rule. No new cross-section instability. S3 (no opener rule) fails `test_numbers_and_letters_end_sentences__ING_200` |
| ING-204, each layer alone | The minimums of 1, the write path for each of the three keys, a corpus write checked on effective values, and the load fallback through the user and corpus layers, as the spec's test list says; `OVERLAP_RULE` alone is unchanged. The defect is only in the interplay of the two rules (U14-R1) |
| Changed signatures | `split_sentences` is called only by `_fragments`; `split_oversize`, `pack`, `placement_for`, `PlacementIndex` and `effective_splitter` have no caller outside their tests yet, and the kickoff tells Tasks 22, 23, 24 and 27 to build one index per version |

## Audit of the FB-U14 re-review

| Finding | Outcome |
|---|---|
| U14-R1 | Fix now, in FB-U14b (the second round on U14): the loader repeats its pass over the cross-key rules until a pass drops nothing, as CFG-103's "the layer below supplies them" implies when two rules share a key |
| U14-R2 | Fix now, in FB-U14b: the work-count test also counts reads of the index's own lists, and fails the three quadratic faults |
| The accident | The scratch worktree vanished mid-run, so six planted faults reached the shared tree for about a minute; the coordinator checked both files equal `66ec0a1` afterwards. Later briefs check that the worktree exists before each planted edit |

## Re-review of FB-U14b

| | |
|---|---|
| Fix under review | commit f08789f (FB-U14b), unchanged at the review's HEAD; spec 03 ING-204; spec 12 CFG-103, CFG-110, CFG-251 step 5 |
| Result | 0 blocker, 1 major, 1 minor. U14-R1 is fixed: every rule holds at once after a load in both layers, each dropped key is listed once, the loop ends. U14-R2 is fixed for the five faults it names, but the work count still misses quadratic scans that read a slice of the text (U14-S1). The fixed point depends on the order the rules are registered in (U14-S2) |

Method: macOS, Python 3.13. One scratch worktree at HEAD (a unique name under the session
scratchpad, removed afterwards); a helper refused each planted edit unless `<dir>/.git` existed
and the file was under `<dir>`, and each fault was restored from a saved copy. Runs:
`PYTHONDONTWRITEBYTECODE=1 PYTHONPATH=<dir>/src:<dir> .venv/bin/python -m pytest -p no:randomly
-p no:cacheprovider -n 0 -q --rootdir=<dir> -c <dir>/pyproject.toml <tests>`, from inside the
worktree. Baseline: 77 passed on the three changed test files. No file in the shared tree was
edited.

### U14-S1: the work-count test does not count reads of a slice of the text, so a quadratic `line_of` or `_byte_of` passes it

| Field | Content |
|---|---|
| ID | U14-S1 |
| Severity | major (D-112) |
| Status | confirmed |
| Requirement | U14-F5 and U14-R2 (placements linear in the version's size), ING-200, spec 03 section 19; D-112 |
| Where | `tests/ingest/test_drafts.py:676-696` (`_CountingText` counts only `count`, `__iter__`, `find` and `splitlines` of the whole text; a slice `text[a:b]` of a `str` subclass is a plain `str`, so every scan of it is free); `src/retrellysrag/ingest/drafts.py:517` and `:562` |
| Scenario | One-line faults that read a prefix of the text per placement, each O(n) per call and O(n²) per version: P4 `line_of` as `return min(1 + self.text[:offset].count("\n"), self._lines)`; P5 `_byte_of`'s last line as `return bs + len(self.text[:offset].encode(self.encoding)) - counts[cs] + step * before`; P6 `line_of` as `return min(1 + len(re.findall("\n", self.text[:offset])), self._lines)`. Each gives the same placements, so only the work test could catch it |
| Evidence | Scratch worktree at HEAD, `tests/ingest/test_drafts.py`: P4 19 passed, P5 19 passed, P6 (`-k work_grows`) 1 passed. Timed over every block's placement (a piece inside each block, blocks with byte ranges) for 4,000, 16,000 and 64,000 blocks: fixed code 0.047, 0.212, 0.904 s; P4 0.194, 2.5, 36.3 s; P5 0.062, 0.404, 3.97 s. P1 and D15 do fail the test, `(616650, 8313954)` each, as the report says |
| Suggested fix | `_CountingText` also counts a slice's length in `__getitem__` (a slice is where every other scan starts), and counts the whole length in `encode`, `rfind`, `index`, `rindex` and `__contains__`; the test's docstring names what it cannot see (a regex run on the whole text, a C call that takes the buffer directly). Exit test: P4, P5 and P6 each fail `test_placement_work_grows_linearly__ING_200`, P1, P2, P3, D13 and D15 still do, the fixed code still passes under the 6 times bound; record the eight in the report |

### U14-S2: which of two broken rules' values survive a load depends on the rules' registration order

| Field | Content |
|---|---|
| ID | U14-S2 |
| Severity | minor |
| Status | confirmed |
| Requirement | ING-204 ("when the effective values break it, the values of all three keys from the highest layer that sets any of them are ignored"), CFG-103, CFG-110 |
| Where | `src/retrellysrag/config/userfile.py:155-161` and `src/retrellysrag/config/resolver.py:123-129` (each rule is checked on the view left by the drops of the rules before it in the same pass; `registry.rules()` lists `OVERLAP_RULE` before `CHUNK_SIZE_RULE`) |
| Scenario | A user file with `target_tokens = 100`, `overlap_tokens = 20`, `min_tokens = 200`. The file's effective values break both rules (20 > 10 % of 100; 200 > 100). The overlap rule, checked first, drops `overlap_tokens` and `target_tokens`; the size rule then holds on the default target 350, so `min_tokens = 200` applies, although the size rule was broken on the values the load read and ING-204 says its keys from that layer are ignored. With `overlap_tokens = 5` instead (only the size rule broken) the load keeps the overlap and drops the minimum and target. Swapping the registration order would keep the overlap of 20 and drop the minimum in the first case. Every outcome keeps every rule, so no document fails; the defect is that the kept set is an accident of order the spec does not state |
| Evidence | Probe on the shared tree's code (`parse_user_bytes` with the default registry): first file gives values `{min_tokens: 200}`, ignored `overlap_tokens`, `target_tokens`; second gives values `{overlap_tokens: 5}`, ignored `min_tokens`, `target_tokens`. The corpus loop has the same form |
| Suggested fix | Either check every rule of a pass on the same view and drop the union of the broken rules' keys before the next pass (order-free, and literal to "when the effective values break it"), or state in CFG-103 that rules are checked in the registry's order, each on the values the earlier drops leave. Exit test (config suite): the first file above ignores `min_tokens` too (or, under the second option, a test pins the stated order); the grid test still passes |

### Checked and found sound

| Item | What was checked |
|---|---|
| Invariant, user file | The loop ends only after a pass in which every validator passed and every rule with a key in the file held on one `_View` of the final values; rules with no key in the file hold on the defaults (350, 512, 60, 0; heartbeat 10, lapse 60). M1 (rule pass's `dropped = True` removed) fails 3 tests, M3 (validator pass's) fails 1, as the report says |
| Invariant, corpus layer | The same argument over the base snapshot's effective values; the user layer is already at its fixed point, so a corpus drop falls back to values that keep the rule. None of the three registered rules holds a `corpus_meta` fact key, so the `is_fact_key` exclusion cannot leave a broken rule with nothing to drop. M2 fails 2 tests |
| Termination | A repeating pass drops at least one key from a finite dict (`present` is non-empty, or a validator raised for a key in `values`); a dropped key leaves `values`, so it is not checked or listed again |
| One notice per key and layer | Each `IgnoredKey` comes from a key leaving `values`; the user file's earlier type and layer checks never put a key into `values`; the corpus `drop` appends only for keys still in `values`, and `log_ignored` logs only `added`. The probe tests assert one `CFG_KEY_IGNORED` per key through the notice log and `corpus_notices`; the grid asserts no key twice per layer over 72 user files and, for each that keeps a value, 24 corpus layerings |
| Validators inside the loop | No registered validator reads the view (`_scope_rules_problem`, both `_scan_rules_problem` checks read only their value), so the extra passes change no production result and no M0 test; CFG-103 counts owners' validators over other keys as its rules, so the deviation is within its text. The test-only `REG_CHAIN` proves the branch (M3, M4) |
| User write path | `_check_result` parses the would-be file through `parse_user_bytes`, so the cascade reaches it; a cross-key drop always takes the written key with it (a rule drops every key of the layer it holds), so no write is accepted while a key the file applies now is lost. The new test fails on M1 |
| Corpus write path | `check_corpus_write` checks each rule of the written key on the effective values, which already lack a stored row the size rule drops; `_check_layer_after` loads the rows through the looping `with_corpus`. With no validator reading other keys, a write cannot keep its own row and lose another through a cascade. The report's M5 and M6 rows show each guard alone refuses the stored-600 case |
| U14-R2 faults | P1 and D15 fail the work test in the scratch worktree with `(616650, 8313954)`. The counts are exact (`bisect` reads a list subclass through `__getitem__`; dict and list walks count their length), so the 6 times bound against a ratio of 4.67 cannot flake |
| Test cost | The three changed files run in under 2 s in one process; the grid test is the slowest at about 0.5 s, unmarked as allowed |

## Audit of the FB-U14b re-review

U14-R1 and U14-R2 are closed. The re-review of the second round found a new major, so by the
"two rounds, then stop" rule the last round, FB-U14c, works against these written lists. It
dispatches no open-ended patch.

**Invariant 1 (U14-S1): the work-count test of `placement_for` fails every super-linear form of the index's helpers.** Each case is a planted fault that must fail the test:

| Case | Fault |
|---|---|
| P1 to P3 | `holder`, `line_of`, `byte_at` scan every block or every line break (U14-R2) |
| P4 | `line_of` as `text[:offset].count("\n")` |
| P5 | `_byte_of` as `len(text[:offset].encode(...))` |
| P6 | `line_of` through `re.findall` on a slice |
| P7 | any other method of `str` the module calls on the text (`find`, `rfind`, `index`, `count`, `encode`, `in`, `splitlines`, `split`), applied to a prefix |
| D13, D15 | the report's earlier faults |

The count is in exact operations, never time.

**Invariant 2 (U14-S2): the values a load keeps do not depend on the order the rules are registered in.** Each pass checks every rule against the same view, and drops together the keys of every rule broken in it. Cases:

| Case | What holds |
|---|---|
| (a) | The reviewer's user file (target 100, overlap 20, minimum 200): both rules are broken, so the keys of both are dropped |
| (b) | The FB-U14b cases still hold |
| (c) | Registering the rules in reverse order gives the same result for each case of the FB-U14b grid |

If FB-U14c's re-review finds a new must-fix, it goes to the owner.

## Re-review of FB-U14c

| | |
|---|---|
| Fix under review | commit cacd7bc (FB-U14c); HEAD differs from it only in the kickoff. Judged against the two invariants and their case tables in "Audit of the FB-U14b re-review"; spec 03 ING-204, spec 12 CFG-103 |
| Result | 0 blocker, 0 major, 1 minor. Invariant 2 holds in every case. Invariant 1 holds for every case of its table; one form outside the table, a whole-container copy of the index's list or array, still passes the work test (U14-T1). No must-fix |

Method: macOS, Python 3.13. One scratch worktree at HEAD (a unique name under the session
scratchpad, removed afterwards). A helper refused each planted edit unless `<dir>/.git` existed and
the file resolved under `<dir>`, required the anchor to occur once, and restored and checked the
file after the run. Runs: `PYTHONDONTWRITEBYTECODE=1 PYTHONPATH=<dir>/src:<dir> .venv/bin/python
-m pytest -p no:randomly -p no:cacheprovider -n 0 -q --rootdir=<dir> -c <dir>/pyproject.toml
<tests>`. No file in the shared tree was edited.

### Invariant 1: the work-count test of `placement_for`

Baseline: `tests/ingest/test_drafts.py` 19 passed.

| Case | Fault rerun | Result |
|---|---|---|
| P1 | `holder` over `range(len(self._starts))` | holds: FAILED `(611562, 8292666)` |
| P2 | `line_of` as `sum(1 for n in self._newlines if n <= offset - 1)` | holds: FAILED `(1410720, 21092480)` |
| P3 | not rerun; same form as P1 and D15 through the same `_CountingList` | holds by the report's run |
| P4 | `self.text[:offset].count("\n")` | holds: FAILED `(6695720, 108171880)` |
| P5 | `len(self.text[:offset].encode(self.encoding))` | holds: FAILED `(3429968, 54471984)` |
| P6 | `re.findall("\n", self.text[:offset])`; also `_WORD.findall(self.text, 0, offset)` | holds: FAILED `(13259120, 215724880)`, `(13410268, 218863484)` |
| P7 | prefix `find`, `rfind`, `count`, `in`, `split`; bounded `rfind`; whole `encode` | holds: each FAILED |
| D13, D15 | as the report | holds: FAILED `(13410268, 218863484)`, `(611562, 8292666)` |

Every other test of the file passed under each fault, so each fault keeps the placements and only
the work test sees it. The counts match the report's exactly.

### Invariant 2: the kept values do not depend on the rules' order

Structural check: in both loops (`config/userfile.py:147-165`, `config/resolver.py:114-132`)
every validator and rule of a pass reads one view built before the pass; `broken` is a set union,
which does not depend on the order of `registry.rules()` or of the layer's keys; the drop runs over
`sorted(broken)`, so the ignored list and its notices have a fixed order. Each repeating pass drops
at least one key still in `values` (a validator's key, or `present`, which is a subset of
`values`), so the loop ends; a dropped key leaves `values`, so it is listed once. Baseline: the two
config test files, 63 passed.

| Case | Evidence | Result |
|---|---|---|
| (a) | N1 (`userfile.py`: `broken.update(present); break`) fails (a) with `[(200, 'user')...] == [(60, 'default')...]`, and (c); N2 (the same in `resolver.py`) fails (a) in the corpus layer, (c) and the corpus write test `[False]` | holds |
| (b) | M1p and M2p (one pass only) fail the FB-U14b probe, grid, write and `REG_CHAIN` tests (4 and 3 failures) | holds |
| (c) | `_reverse_rules` patches `KeyRegistry.rules` at class level, so both loaders and the write path see the reverse list; the test asserts the reversal and its restore, and compares exact tuples over more than 72 loads. N3 and N4 (first broken validator only) fail the validator test | holds |

### The behaviour change

A layer whose values break two rules on the view the load read now loses the keys of both.
ING-204 says "when the effective values break it, the values of all three keys from the highest
layer that sets any of them are ignored", and CFG-103 says the same for every rule; both are
stated per rule on the effective values, with no order among rules. The old order kept the
minimum of 200 in case (a) although the size rule was broken on the values read, so the new
result is the literal one. After a drop, the layer below supplies the keys: for the user file the
defaults, which keep every rule; for the corpus layer the user layer, which is already at its
fixed point. So "the next layer down" of ING-204 is still reached.

The corpus writes now refused (stored target 600 and overlap 100, write `min_tokens = 20`) are
writes whose own row the load would ignore, so refusing them follows ING-204's "a write ... that
would break it is refused" and CFG-251 step 5. A broken layer can still be repaired: an unset
is refused only when it makes a row ignored that the load applies now (`storage/settings.py`,
`_check_layer_after`), and the rows of a broken layer are already ignored. Example traced: stored
target 600, overlap 100; `unset target_tokens` leaves overlap 100, already ignored, so the unset
is accepted.

M0: STO-199 is a one-rule case, unchanged by a union over one rule; no registered validator reads
the view, so the validators' new single view changes no production result. The suites `config`,
`storage-core`, `pipeline` and `interfaces` pass in the scratch worktree at HEAD (2239 passed; the
shared tree's count differs by the uncommitted tests of another agent).

### The test's stated blind spots

The docstring of `_CountingText` names three: a method called unbound on `str`, a C function other
than `re` that reads the buffer (`codecs`, `unicodedata`), and a pattern reached through another
module's name. `drafts.py` uses none of them in `PlacementIndex`'s query methods or in
`placement_for`: it imports neither `codecs` nor `unicodedata`, has no `str.<method>(` call, and its
one pattern `_WORD` and `split_sentences` serve only the chunking helpers, which `placement_for` does
not call. `line_count(text)` from `assemble` runs once in `__init__`, before the count starts, and
calls `text.count`, which would be counted anyway.

### U14-T1: a whole copy of the index's line-break list or byte array passes the work test

| Field | Content |
|---|---|
| ID | U14-T1 |
| Severity | minor |
| Status | confirmed |
| Requirement | Invariant 1 of the audit, case P2 ("`line_of` scans every line break"); U14-F5, ING-200; D-112 |
| Where | `tests/ingest/test_drafts.py:777-806` (`_CountingList` counts `__getitem__`, `__iter__`, `__reversed__`, `__contains__`, `index`, `count`, but not `copy` or `__add__`); `:832-866` (`_CountingArray`'s docstring says "the whole length for a copy out of it", but the buffer protocol, used by `bytes()` and `memoryview()`, calls no method) |
| Scenario | One-line faults, each O(n) per placement and O(n²) per version, that keep every placement: `line_of` as `bisect_right(self._newlines.copy(), offset - 1)`; the same with `self._newlines + []`; `_byte_of`'s return with `+ 0 * len(bytes(counts))`; `memoryview(counts)[offset]` in place of `counts[offset]`. A fifth, `bytes(self.text, "utf-8")` in `line_of`, is in the docstring's named class ("a C function other than `re`") and is listed for completeness only |
| Evidence | Scratch worktree at HEAD, `tests/ingest/test_drafts.py`: each of the five gives 19 passed. `tuple(self._newlines)`, by contrast, fails with `(1410720, 21092480)`, since it iterates. No code in `drafts.py` copies a list or the array, so the defect is the test's reach, not a slow placement today. Minor rather than major: the faults are whole-container copies through C fast paths, not a plausible edit of a lookup |
| Suggested fix | Count `copy`, `__add__`, `__radd__`, `__mul__` and `__rmul__` in `_CountingList` and `_CountingArray` (each the container's length), and name the buffer protocol (`bytes()`, `memoryview()`) among the blind spots in the docstrings, correcting `_CountingArray`'s claim. Exit test: the two list faults above fail `test_placement_work_grows_linearly__ING_200`, the fixed code passes under the 6 times bound, and the report records both |

### Checked and found sound

| Item | What was checked |
|---|---|
| Invariant 1 cases | P1, P2, P4, P5, P6 (two forms), seven P7 forms, D13, D15 each fail the work test alone, with the report's counts |
| Count restore | The test swaps `drafts.re` and each compiled pattern in `monkeypatch.context()` and asserts both names restored; `_CountingText.reads` and `_COUNTS` change through `monkeypatch` only |
| Invariant 2 cases | (a), (b), (c) hold; N1 to N4, M1p and M2p fail the named tests in the scratch worktree with the report's messages |
| Termination and one notice per key | `broken` is a subset of `values`; a dropped key leaves `values` |
| Spec agreement | The union drop is the literal reading of ING-204 and CFG-103 on the values the load read; the extra corpus refusals are writes whose own row the load would ignore; a broken layer can still be cleaned by `unset` |
| M0 | STO-199 and the registered validators are unaffected; four suites pass at HEAD |
| Test cost | The changed config and drafts files run in about 2.3 s and 0.3 s in one process; no test is over 1 s |

## Audit of the FB-U14c re-review

Every case of both invariants holds; no must-fix.

| Finding | Outcome |
|---|---|
| U14-T1 | Fixed by the coordinator: `_CountingList` counts `copy`, `+` and `*`, and `_CountingArray` counts `tobytes`, `__copy__`, `+` and `*`; the docstrings name `list(...)`, `bytes(...)` and `memoryview(...)` as blind spots. Planted in a scratch worktree, `self._newlines.copy()` and `self._newlines + []` in `line_of` each fail `test_placement_work_grows_linearly__ING_200`, which passes on the code as it is |

U14 is closed.
