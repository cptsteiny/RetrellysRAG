# M1 P2 FB-U17d: the give-back's cost, one memory limit on every system, the code parser's memory

| | |
|---|---|
| Batch | FB-U17d of `docs/plans/2026-12-10-m1-p2-ingestion.md` (Tasks 16, 19 and 20), from `docs/plans/reviews/m1-p2-u17.md`, "Re-review of FB-U17c" and the audit after it |
| Scope | U17-T1, U17-T2 (owner, 2026-12-19), the code parser's memory, U17-T3, U17-T4; the syntax bound for code files (owner, 2026-12-20, option (a)) |
| Result | All done, tests passing on Python 3.13 and 3.12. Code parser rewritten (output byte-identical up to the bound) and given a syntax bound of 2 MiB; code parser revision 1 to 2. 18 new tests, 3 changed tests. Nothing committed |
| Python | 3.13 for the work; my test files also on 3.12 |

## The syntax tree of a large code file, and the bound (owner, 2026-12-20)

The brief's item 3 assumed that removing the parser's own structures would bring an honest large
code file well under the limit. It does not: `tree-sitter`'s own tree is most of the memory.

| File | Input | Tree alone | Parse before / after the rewrite (peak RSS growth) |
|---|---|---|---|
| `x = 1` x 500,000 (`code:python`, the re-review's probe) | 2.86 MiB | 416 MiB (145 bytes a byte) | 851 / 499 MiB |
| SQL dump, 239,381 `INSERT` rows (U18-F1's test) | 20.0 MiB | 851 MiB (43 bytes a byte) | about 1.4 GB / 995 MiB |
| Real Python files from the venv (6 files, 0.21 to 0.69 MiB) | | 7 to 46 bytes a byte | |

With the multiple at 8, the 20 MiB dump failed `document_too_large`. I brought three options to
the coordinator. The owner chose (a): code files up to a size bound `[CAL]` are parsed with their
grammar, and larger ones take ING-243's fallback; the multiple stays at 8.

**The bound: `codechunk.SYNTAX_MAX_BYTES` = 2 MiB (2,097,152 bytes of the file).** Calibration,
full parse (`run_request` and the answer's encoding), peak RSS growth in a fresh process:

| Input at the bound's size | Growth | Bytes a byte |
|---|---|---|
| Honest code cut to 2.00 MiB: `idna/uts46data.py` (a data table) | 122 MiB | 61 |
| `pypdf/_codecs/adobe_glyphs.py` (a data table) | 120 MiB | 60 |
| SQL dump (U18-F1's rows) | 102 MiB | 51 |
| `numpy/_core/tests/test_multiarray.py` | 96 MiB | 48 |
| `huggingface_hub/hf_api.py` | 65 MiB | 32 |
| `numpy/f2py/src/fortranobject.c` (C) | 54 MiB | 27 |
| `numpy/ma/core.py` | 44 MiB | 22 |
| Dense hostile code at 1 MiB, per byte: Ruby `x` lines 544, Kotlin `x` 359, Python `x` 350, Bash 302, Go `x()` 294, C# 288, Python `x=1` 274, Rust 248, TSX 226, JavaScript and TypeScript `x;` 216, Java 172, SQL `select 1;` 128, C and C++ `x;` 121 | | |

An honest file at the bound grows the parse at most 122 MiB, under a quarter of the 512 MiB room.
The test at the bound passes with half the room. A hostile dense file at the bound would need up
to about 1.1 GB; it is stopped by the memory limit (`document_too_large`), which is that limit's
job. A bound low enough for the densest hostile input (about 0.5 MiB) would take the units from
many honest files of 0.5 to 2 MiB (for example `hf_api.py`, 0.69 MiB).

**What a file over the bound gives:** the file block as before (whole text, exact character and
byte ranges, `encoding`, `generated` false), `units` 0, no `unit_table`, `grammar` and
`error_fraction` null (not tried), and the warning `syntax_too_large`. The chunker then takes its
fallback branch with no change (`chunk_code`: no units, so runs of non-blank lines are packed;
`symbol_path` null). The checks run in this order: generated (ING-245), then a missing grammar
(ING-246, so its notice is still given), then the bound.

**Parser revision:** `CodeParser.version` "1" to "2". Output for files over 2 MiB changes, so by
ING-105 their versions go `stale_processing`. Up to the bound, the output is unchanged: the
1,573-parse comparison below covered only files under 2 MiB, and the bound's branch is not taken
for them.

**U18-F1's test** (`test_large_code_file_parses_within_the_answer_bound__ING_103`). It asserted:

- (1) the 20 MiB dump parses through the real pool;
- (2) the result's text is the whole file;
- (3) its statements are one per row, and the file block's `units` equals the unit blocks, which
  equal the rows plus the prelude;
- (4) three sampled statements have the row's text and exact byte ranges;
- (5) `ANSWER_LIMIT_BYTES` is 64 MiB.

It still asserts (1), (2) and (5), and now that the dump took the fallback: no units, no
`unit_table`, `grammar` and `error_fraction` null, the warning, and the file block's exact ranges.
Clauses (3) and (4) moved to `test_code_file_at_the_syntax_bound_is_parsed_into_units__ING_243__ING_103`,
a dump of exactly 2 MiB through the pool. U18-F1's own clause, that the answer does not carry each
unit's text, stays with `test_code_answer_within_three_times_the_input__ING_103`. Planted faults: B2
(no bound) fails the U18-F1 test with `document_too_large`; B4 (unit blocks sent in the answer,
U18-F1's fault) fails the three-times test.

Both pooled code tests now start the child through `tests/support/parse_fakes.py`: the production
loop and parsers of the test's own tree. The planted faults showed why. `python -I -m
retrellysrag.ingest.parse_child` imports the installed (main) tree, so a fault planted in a
scratch worktree never reached the child: B1 first passed, and B3 failed for the wrong reason.

## Items from the audit and how each was met

| Item | What changed | Tests |
|---|---|---|
| U17-T1: `superseded` charges only the change | `blocks.superseded`: while `old` is still charged on its own, the replacement's charge is the old charge less the changed fields' old sizes plus their new sizes (`_member_size`, which `_object_size` now uses too). Unchanged fields are the same objects and are never measured again. A part still charged on its own in a changed field is taken in. An `old` made outside the budget, or taken in, gives a replacement charged in full (as before). Office's `vanished` and its text pass go through the same function, so `office.py` needed no edit | `test_superseded_charges_only_the_change__ING_103`; `test_html_hidden_regions_after_a_large_table_cost_linear_time__ING_103` (the 2.3 MiB probe: 200,000 cells, each measured once; a 1 MiB paragraph measured as often after 200 hidden paragraphs as after 1); `test_office_hidden_paragraphs_after_a_long_one_cost_linear_time__ING_103` (Word, 1 vs 100 hidden paragraphs) |
| U17-T1: `vanished` does nothing to a block already flagged | `html.Builder.vanished` leaves the last block alone when its `flags` is already `[hidden_text_dropped]` | `test_html_vanished_leaves_a_flagged_block_alone__ING_103` |
| U17-T1 exit: the probe in linear time | The probe now parses with 200,000 cell measurements; at 55890b6 it took 119 s. Through `run_request` it takes 1.17 s in the test, with a spy on every measurement | as above |
| U17-T4: the old charge given back after the replacement exists | `superseded` checks the change first, makes the replacement with its own charge suppressed (`OutputBudget._precharged`), then swaps the two entries and adjusts `used` by the difference (read at the end, so a refund during the call is not lost). The window that remains, from the return until the caller drops `old`, is one object of the model whose parts the replacement shares. This is recorded in the docstring, with RTF's `_flagged` as the caller that holds the old list until its new one exists. I may not edit `rtf.py` | `test_superseded_gives_the_old_charge_back_after_the_replacement_exists__ING_103` |
| U17-T3: three planted faults | New tests, each failing on its fault (P2, P3, P4 below) | `test_dropped_cells_and_regions_give_their_charge_back__ING_103` (16 cells and 16 regions of 1 MiB made and dropped under a 4 MiB cap); `test_long_text_outside_ascii_is_counted_in_bytes__ING_103` (1.5 million `é`, `😀`, and a mixed text: `json_size` equals the encoder's; a 6 MiB emoji block fails a 4 MiB budget) |
| U17-T2: one memory limit on all three systems | `parse_pool`: when a child reports ready, the pool checks that the pid it names is the child or a process under it (on Windows the interpreter the venv launcher starts) and notes its resident memory. While a request runs, the waiting caller samples that memory every `MEMORY_POLL_S` (0.01 s `[CAL]`). Past (memory when the request was sent) + `PARSE_MEMORY_BYTES` (8 x 64 MiB = 512 MiB `[CAL]`) + the input file's size, it stops the interpreter at once (`psutil` suspend), tells the reader to leave, and the parse fails `ING_PARSE_FAILED`, cause `document_too_large`; the child is retired and killed as for any failure. An idle child holding more than `HELD_MEMORY_BYTES` (128 MiB `[CAL]`) above its memory at ready is replaced before its next request. The static limits stay as a backstop (2 GiB: Linux `RLIMIT_AS`, the Windows job object). In the child, a `MemoryError` now crosses as `document_too_large` | `test_parse_memory_limit_follows_the_input__ING_103`, `test_parse_memory_limit_counts_from_the_request__ING_103`, `test_child_holding_memory_is_replaced_before_the_next_request__ING_103`, `test_child_past_the_limit_is_stopped_at_once__ING_103`, `test_ready_pid_outside_the_child_fails_the_start__ING_103`, `test_sample_of_a_gone_child_is_none__ING_103`, `test_memory_backstop_is_above_the_sampled_limit__ING_103`; changed `test_child_memory_limit__ING_103` (every system now fails `document_too_large`) and the `test:memory_error` row of `test_crash_and_malformed_answer_fail_only_that_document__ING_103` |
| The syntax bound (owner, 2026-12-20) | `codechunk.SYNTAX_MAX_BYTES` (2 MiB `[CAL]`) and `WARNING_SYNTAX_TOO_LARGE`. In `CodeParser.parse`, after the grammar check, a file over the bound is not parsed (see the section above). Revision 1 to 2 | `test_code_file_at_the_syntax_bound_is_parsed_into_units__ING_243__ING_103` (exactly 2 MiB, real pool with half the memory room: units, texts, byte ranges); `test_code_file_just_over_the_syntax_bound_takes_the_fallback__ING_243__ING_103`; `test_code_file_over_the_syntax_bound_is_chunked_by_the_fallback__ING_243` (`test_codechunk.py`); changed `test_large_code_file_parses_within_the_answer_bound__ING_103` |
| Code parser: no whole unit tree, row list or column lists before the block | `code.py`: members are read with a tree cursor, one child at a time (no `children` list). Units are given as a stream, and rows are written straight into `codechunk.UnitTableWriter` (the columns), parent before children. A definition's signature ends at its body's first member, which is where its first unit starts, so the row is written before its children. Held: one container's open run of comment leads, and the root's statements before its first definition (the prelude), each as two `array('q')` columns of offsets. `_ByteMap` uses arrays. The line-length check scans without a list of lines. The tree is freed before the file block is made. `codechunk.unit_table` keeps its signature and uses the writer | Byte-identical: the existing `test_code.py` and `test_codechunk.py` (126 tests), and old vs new answers compared over 1,573 parses (below). Memory: `test_code_parser_holds_little_beyond_its_syntax_tree__ING_103` |

## Measurements

All on macOS (Apple silicon), Python 3.13, a fresh process per row.

### Every parser with the reviewer's `amp.py` after the change

In process, with the output budget but no memory limit. "Before" is the re-review's figure.

| Probe (reviewer's `amp.py` case) | Input | Outcome | Peak RSS growth before | After |
|---|---|---|---|---|
| `codea` `x = 1` x 500,000 | 2.86 MiB | ok, answer 14.3 MiB | 851 MiB | 502 MiB |
| `codea` x 250,000 | 1.43 MiB | ok | 424 MiB | 264 MiB |
| `codex` `x` x 250,000 | 0.48 MiB | ok | 352 MiB | 179 MiB |
| `code` `def f(): pass` x 100,000 | 1.72 MiB | ok | not given | 126 MiB |
| `csvon` `x,y` x 2,000,000 | 7.63 MiB | `answer_too_large` | 778 MiB | 782 MiB |
| `csvoff` x 1,000,000 | 3.81 MiB | `answer_too_large` | 425 MiB | 425 MiB |
| `csvwide` | 3.82 MiB | `answer_too_large` | not given | 208 MiB |
| `yaml` `- a` x 1,000,000 | 3.81 MiB | ok, 11 s | 520 MiB | 520 MiB |
| `yamlflow` | 1.91 MiB | ok | 505 MiB | 505 MiB |
| `xml` `<a/>` x 1,000,000 | 3.81 MiB | `answer_too_large` | 438 MiB | 438 MiB |
| `html` `<p>x` x 1,000,000 | 3.81 MiB | `answer_too_large` | 364 MiB | 364 MiB |
| `htmlb` | 0.57 MiB | `resource_limit` | not given | 3 MiB |
| `json` one key, 1,000,000 `[]` | 2.86 MiB | ok | 73 MiB | 73 MiB |
| `jsonarr` | 2.86 MiB | `answer_too_large` | not given | 101 MiB |
| `text` | 2.86 MiB | `answer_too_large` | 92 MiB | 92 MiB |
| `md` 40,000 paragraphs | 0.11 MiB | ok | not given | 85 MiB |
| `rtf`, `rtfg` | 1.14, 1.91 MiB | ok | 15 MiB | 4, 0 MiB |
| `pdf` 250,000 runs | 8.05 MiB | `answer_too_large` | 104 to 245 MiB | 233 MiB |
| `pdfl` | 2.13 MiB | ok | | 139 MiB |

Only the code parser changed. The other rows are what the limit now holds; the next table shows
it doing so through the pool.

### Through a real `ParsePool` (production child, default limits)

Peak is the interpreter's RSS growth from the request, sampled every 2 ms from outside. The limit is
512 MiB plus the input.

| File | Input | Outcome | Peak growth | Time |
|---|---|---|---|---|
| `x = 1` x 500,000 | 2.86 MiB | ok, 500,002 blocks | 510 MiB | 3.8 s |
| `x = 1` x 700,000 | 4.01 MiB | `document_too_large` | 520 MiB | 0.7 s |
| YAML `- a` x 1,500,000 | 5.72 MiB | `document_too_large` | 518 MiB | 10.4 s |
| Markdown `x` paragraphs x 2,000,000 (N1) | 5.72 MiB | `document_too_large` | 520 MiB | 0.7 s |
| HTML `<p>x` x 3,000,000 | 11.44 MiB | `document_too_large` | 544 MiB | 0.7 s |
| XML `<a/>` x 3,000,000 | 11.44 MiB | `document_too_large` | 528 MiB | 0.4 s |
| CSV `x,y` x 4,000,000 | 15.26 MiB | `document_too_large` | 545 MiB | 0.4 s |
| JSON 3,000,000 `[]` | 8.58 MiB | ok | 226 MiB | 0.3 s |

Before the immediate stop was added, the same run showed Markdown at 667 MiB and HTML at 643 MiB:
after detection the pool waited for its reader thread (it polls every 50 ms) before the kill.

### Honest large documents: the choice of the multiple

Generated documents of ordinary shape (paragraphs of 2 to 6 sentences, tables, headings): script
`gen.py` in the session's scratch folder, run at scales 0.7, 1 and 2.5. "x cap" is (growth less input) / 64 MiB.

| Document | Input | Outcome, answer | Peak growth | x cap |
|---|---|---|---|---|
| xlsx, 100,000 rows x 5 | 4.47 MiB | ok, 60.2 MiB | 445 MiB | 6.88 |
| xlsx, 70,000 rows | 3.13 MiB | ok, 42.2 MiB | 336 MiB | 5.20 |
| PDF, 3,750 pages | 16.25 MiB | ok, 52.3 MiB | 359 MiB | 5.35 |
| PDF, 1,500 pages | 6.50 MiB | ok, 20.9 MiB | 154 MiB | 2.31 |
| CSV, 250,000 rows x 10 | 16.83 MiB | `answer_too_large` | 388 MiB | 5.80 |
| CSV, 175,000 rows | 11.75 MiB | `answer_too_large` | 315 MiB | 4.73 |
| Markdown | 19.00 MiB | `answer_too_large` | 299 MiB | 4.37 |
| Markdown | 7.62 MiB | ok, 30.6 MiB | 134 MiB | 1.98 |
| XML records | 14.63 MiB | ok, 53.0 MiB | 183 MiB | 2.63 |
| HTML | 13.59 MiB | ok, 41.0 MiB | 131 MiB | 1.83 |
| HTML | 34.00 MiB | `document_too_large` (the HTML budget) | 222 MiB | 2.93 |
| YAML | 7.62 MiB | ok, 15.5 MiB | 189 MiB | 2.83 |
| Text | 15.65 MiB | ok, 58.7 MiB | 129 MiB | 1.78 |
| JSON | 18.48 MiB | ok, 39.9 MiB | 100 MiB | 1.27 |
| docx, 38,750 paragraphs | 3.20 MiB | ok, 28.3 MiB | 122 MiB | 1.85 |
| EPUB, 50,000 paragraphs | 4.27 MiB | ok, 38.8 MiB | 92 MiB | 1.36 |
| RTF | 14.11 MiB | ok, 27.5 MiB | 76 MiB | 0.97 |
| pptx, 1,000 slides | 1.11 MiB | ok, 4.9 MiB | 36 MiB | 0.55 |
| Code, real (`numpy/ma/core.py` x 10) | 2.79 MiB | ok | tree 43 MiB | |
| Code, `x = 1` x 500,000 | 2.86 MiB | ok | 499 to 510 MiB | 7.75 |
| Code, SQL dump (U18-F1), before the bound | 20.00 MiB | ok in process | 995 MiB | 15.2 |

The heaviest honest successes need about 7 times the cap (the xlsx sheet, a dense code file), so
I chose 8: those still parse, and the hostile probes fail in under a second. Every document in the
table was also run through the pool at the multiple chosen, and each gave the outcome shown
(xlsx 444 MiB, PDF 382 MiB). The exception was the SQL dump, which now takes the fallback past the
syntax bound. Margins differ by system:
glibc's allocator holds memory differently from macOS's, which CI will show.

Held memory: a child that has loaded every parser library holds 66 MiB above its start. After a
run of the large documents it held 395 MiB. Hence `HELD_MEMORY_BYTES` = 128 MiB: a child that has
loaded every library is kept, and one holding a past parse's memory is replaced.

Sampling: one `memory_info` call costs 1.2 µs. A touched 1 GiB `bytearray` was written at about
21 GB/s, and Python object building ran at about 1 to 3 GB/s. So the overshoot past the limit is
what the child allocates in one interval (10 ms; 15.6 ms on Windows timers) and during the stop:
measured 1 to 21 MiB above in the pool table, and at most about 200 MiB for a single C allocation
written at memory speed. On Linux and Windows the static limit catches an allocation that large.

## Error classes at the new boundaries

| Boundary | Error | Class |
|---|---|---|
| A sample past the limit (`_exchange`) | `ING_PARSE_FAILED`, `document_too_large` | Fail the document, not retried; the child is retired (stopped, then its tree killed) |
| A sample of a child that is gone (`psutil.NoSuchProcess`, a zombie included) | none: no sample | The reader finds the pipe's end: `child_exited` |
| Any other `psutil` error while sampling | propagates unchanged | `_exchange` stops the reader and re-raises; `parse` retires the child; the caller sees it (neither the child's nor the document's fault, by the allow-list rule) |
| Ready frame with a pid that is not the child or under it, or that is gone | start fails | `spawn_failed`, retried |
| The stop at detection fails because the child is gone | none | as a gone child |
| `MemoryError` in the child (the static limit) | `ING_PARSE_FAILED`, `document_too_large` | Fail, not retried |
| A child idle above the held bound | none | Replaced before the next request, like a dead child; not the document's fault |
| `superseded` past the budget | `ING_PARSE_FAILED`, `answer_too_large` (unchanged); nothing is made, and the budget stays passed | Fail |

## Files

Created: `tests/ingest/test_parse_memory.py`, `tests/support/parse_memory_fakes.py`.

Changed (mine): `src/retrellysrag/ingest/blocks.py`, `parse_child.py`, `parse_pool.py`,
`parsers/html.py`, `parsers/code.py`, `codechunk.py`; `tests/ingest/test_parse_child.py`,
`tests/ingest/parsers/test_html.py`, `tests/ingest/parsers/test_code.py`,
`tests/ingest/test_parse_pool.py`. `office.py`, `rtf.py`, `tables.py`, `keys_ingest.py` and
`metadata.py` are untouched by me (other agents changed some of them during this batch).

Parser revisions: the code parser goes from revision 1 to 2, since the syntax bound changes the
output for files over 2 MiB. HTML: none, since its guard changes no output. The code rewrite is
byte-identical below the bound, and `superseded` changes only the charge. (Corrected by FB-U17e,
U17-Y5.)

## Requirement IDs covered by passing tests

ING-103: the budget's give-back costs only what changed, and its timing and sizes (T1, T3, T4);
the parse memory limit on every system, the recycling, the backstop and the `document_too_large`
cause (T2); the code parser's own memory; the syntax bound and its fallback, with U18-F1's 20 MiB
dump. ING-243: the fallback for a file over the syntax bound. Each test name above carries its
IDs (`__ING_103`, `__ING_243`).

## Red runs

T1 and T4 tests, against the source at the start of the batch (main tree, before any `src/` edit):

```
test_superseded_charges_only_the_change__ING_103        AssertionError: (['Block', 'TableGrid', 'TableCell'], [5, 1048576, 100])
test_superseded_gives_the_old_charge_back_after_the_replacement_exists__ING_103   assert [0] == [1049047]
test_html_hidden_regions_after_a_large_table_cost_linear_time__ING_103   AssertionError: a table cell was measured twice
test_office_hidden_paragraphs_after_a_long_one_cost_linear_time__ING_103   AssertionError: [3, 102]
4 failed, 2 passed, 15 deselected
```

The two that passed are the T3 tests of existing code (`dropped_cells`, `outside_ascii`); their red
is the planted faults P2, P3 and P4. The Office test's first run failed on its fixture (a 1 MiB
run of one letter compresses past SEC-092's ratio); it now uses seeded random letters.

```
test_html_vanished_leaves_a_flagged_block_alone__ING_103   AssertionError: [2, 41]   (1 failed)
test_crash_and_malformed_answer_fail_only_that_document__ING_103   AssertionError: test:memory_error ... 'exception' != 'document_too_large'
```

Memory limit, main tree before the pool change: the three tests failed only with `AttributeError`
(no `PARSE_MEMORY_BYTES`, `HELD_MEMORY_BYTES`). The behaviour red was the same tests in a scratch
worktree of HEAD, with the patched names allowed to be absent (`raising=False`):

```
test_parse_memory_limit_follows_the_input__ING_103   Failed: DID NOT RAISE RagError   (20.2 s: the fake held 96 MiB for its 20 s, then answered)
test_child_holding_memory_is_replaced_before_the_next_request__ING_103   assert (96216 != 96216)
2 failed, 1 deselected in 20.58s
```

The immediate stop, with `_suspend` wired in as a no-op first: `AssertionError: ([51], 72)`, then
`([52], 71)` (the fake made 20 more pieces after detection).

Code parser memory test, in a scratch worktree of HEAD: `AssertionError: 137 a byte` (`assert
(163574083 - 81600144) < (32 * 600000)`). That run was at the first bound, 32; the bound is now 24
(fault C5).

The syntax bound, with the two constants added to `codechunk.py` and no parser change (the first
run failed only with `ImportError` on the names):

```
test_large_code_file_parses_within_the_answer_bound__ING_103   RagError: ING_PARSE_FAILED (document_too_large in the pool)
test_code_file_just_over_the_syntax_bound_takes_the_fallback__ING_243__ING_103   assert (24775 == 0)
test_code_file_over_the_syntax_bound_is_chunked_by_the_fallback__ING_243   assert 149798 == 0
3 failed, 1 passed
```

The test at the bound passed, since the code already parsed such a file; its red is B1 and B3.

`counts_from_the_request`, `ready_pid`, `gone_child` and the backstop test were written after the
code they test. Their red is the planted faults M3, M5, M8 and M9.

## Guards and branches, with test and mutant

| Guard (named failure) | Test | Mutant |
|---|---|---|
| `superseded` charges the change only (T1) | `superseded_charges`, HTML and Office `linear_time` | F1 |
| Old charge given back after the replacement exists (T4) | `after_the_replacement` | F2 |
| Changed fields' old sizes taken off (exact count) | `superseded_charges` | F3 |
| A pending part in a changed field taken in once | `superseded_charges` | F4 |
| The replacement not charged again in `__post_init__` | `superseded_charges`, `after_the_replacement` | F5 |
| `vanished` leaves a flagged block alone (T1) | `vanished_leaves` | F6 |
| A dropped cell or region gives its charge back (T3) | `dropped_cells` | P2, P3 |
| Long non-ASCII text counted in bytes (T3) | `outside_ascii` | P4 |
| A body's closing token is not its last member's | existing code tests | C1 |
| A lead after a gap ends the run | existing code tests | C2 |
| A one-statement prelude has no child | existing code tests | C3 |
| Signature ends where the first member starts | existing code tests | C4 |
| No list of a container's children | `holds_little` | C5 |
| A file at the bound is parsed with its grammar (the bound is exclusive) | `at_the_syntax_bound` | B1 |
| A file over the bound takes the fallback | `just_over`, `chunked_by_the_fallback`, U18-F1's test | B2 |
| A file at the bound stays well under the memory limit (half the room) | `at_the_syntax_bound` | B3 |
| The sampled limit | `follows_the_input`, `stopped_at_once`, `child_memory_limit` | M1, M1b |
| The input's size in the limit | `follows_the_input` | M2 |
| Counted from the request, not from ready | `counts_from_the_request` | M3 |
| A child holding memory is replaced | `holding_memory` | M4 |
| The ready pid must be the child or under it | `ready_pid` | M5 |
| The child stopped at detection | `stopped_at_once` | M6 |
| `MemoryError` is `document_too_large` | `crash_and_malformed` | M7 |
| A gone child's sample is none | `gone_child` | M8 |
| The backstop above the sampled reach | `backstop` | M9 |

## Planted faults

Scratch worktree of 3e3de94 (`git worktree add --detach <scratch>/fb-u17d HEAD`). None of my files
changed between it and the later HEAD. My six source files and seven test files were copied in; the
baseline in that worktree was 244 passed plus the SQL dump test. One textual edit at a time,
restored by the script (`plant.py` in the session's scratch folder). Command, from `<wt>`:
`PYTHONDONTWRITEBYTECODE=1 PYTHONPATH=<wt>/src:<wt> timeout 300 <repo>/.venv/bin/python -m pytest
-p no:randomly -p no:cacheprovider -n 0 -q --tb=line <tests>`. The worktree is removed.

| Fault (one-line change) | File | Tests | Result |
|---|---|---|---|
| F1 `superseded` always falls back to `replace` (`if True or ...`) | `blocks.py` | `test_parse_child.py -k 'superseded_charges or linear_time'` | 3 failed (`(['Block', 'TableGrid', 'TableCell'], ...)`) |
| F2 `budget.used -= old_size` before the replacement is made | `blocks.py` | `-k after_the_replacement` | 1 failed (`[0] == [1049047]`) |
| F3 changed fields' old sizes not taken off | `blocks.py` | `-k superseded_charges` | 1 failed (`1251019 == 1251017`) |
| F4 changed field sized with no pending map | `blocks.py` | `-k superseded_charges` | 1 failed (`2829 == 1658`) |
| F5 `_charge` does not return on `_precharged` | `blocks.py` | `-k 'superseded_charges or after_the_replacement'` | 2 failed |
| F6 `vanished` guard back to `if self.blocks:` | `html.py` | `test_html.py -k vanished_leaves` | 1 failed (`[2, 41]`) |
| P2 `TableCell.__del__` body `pass` | `blocks.py` | `test_parse_child.py -k dropped_cells` | 1 failed (`answer_too_large`) |
| P3 `Region.__del__` body `pass` | `blocks.py` | `-k dropped_cells` | 1 failed (`answer_too_large`) |
| P4 `size = len(text) or sum(...)` in the slice branch | `blocks.py` | `-k outside_ascii` | 1 failed (`3000647 == (6000671 - 24)`) |
| C1 a delimited body's last token extends its member | `code.py` | `test_code.py test_codechunk.py` | 5 failed |
| C2 no flush of the lead run at a gap (`if False:`) | `code.py` | same | 2 failed |
| C3 prelude children when `len > 0` | `code.py` | same | 12 failed |
| C4 `sig_end = first.end` | `code.py` | same | 5 failed |
| C5 `kids = list(container.children)` before the cursor | `code.py` | `test_code.py -k holds_little` | 1 failed (`29 a byte`). At the first bound (32) it passed, so the bound is now 24 |
| M1 the sample never fires (`rss is not None and False`) | `parse_pool.py` | `test_parse_memory.py -k 'follows_the_input or stopped_at_once'` | 2 failed (`DID NOT RAISE RagError`), 41.8 s |
| M1b same | `parse_pool.py` | `test_parse_pool.py -k child_memory_limit` | 1 failed (`DID NOT RAISE RagError`) |
| M2 limit without `+ input_size` | `parse_pool.py` | `-k follows_the_input` | 1 failed (`RagError` on the 96 MiB input) |
| M3 `start = child.ready_rss` | `parse_pool.py` | `-k counts_from_the_request` | 1 failed (`RagError`) |
| M4 `_holds_too_much` returns False | `parse_pool.py` | `-k holding_memory` | 1 failed (`(5371 != 5371)`) |
| M5 pid check removed | `parse_pool.py` | `-k ready_pid` | 1 failed (`'timeout' == 'spawn_failed'`) |
| M6 `suspend()` replaced by `pass` | `parse_pool.py` | `-k stopped_at_once` | 1 failed (`([52], 67)`) |
| M7 `MemoryError` branch `if False:` | `parse_child.py` | `test_parse_pool.py -k crash_and_malformed` | 1 failed (`test:memory_error`) |
| M8 `except psutil.NoSuchProcess` replaced by `except ZeroDivisionError` | `parse_pool.py` | `test_parse_memory.py -k gone_child` | 1 failed (`psutil.NoSuchProcess`). With the crash table as its test it passed (the reader sees the end first), so the direct test was added |
| M9 `DEFAULT_MEMORY_LIMIT_BYTES = 1 * 1024**3` | `parse_pool.py` | `-k backstop` | 1 failed (`1073741824 >= (2 * 775946240)`) |

The syntax bound's faults ran in a second scratch worktree of 759aeaa
(`<scratch>/fb-u17d-b`, removed afterwards), with my six source files and nine test and support
files copied in; baseline `130 passed` for `test_code.py` and `test_codechunk.py`. Same command;
script `plant2.py`.

| Fault (one-line change) | File | Tests | Result |
|---|---|---|---|
| B1 `len(data) >= SYNTAX_MAX_BYTES` | `code.py` | `test_code.py -k syntax_bound` | 1 failed (`'syntax_too_large' not in ('syntax_too_large',)`, at the bound) |
| B2 the bound's branch `elif False:` | `code.py` | `test_code.py test_codechunk.py -k 'syntax_bound or large_code_file'` | 3 failed (U18-F1's test `RagError` `document_too_large`; just over: `(24775 == 0)`; the fallback chunks) |
| B3 `SYNTAX_MAX_BYTES = 8 * 1024 * 1024` | `codechunk.py` | `test_code.py -k at_the_syntax_bound` | 1 failed (`RagError`: an 8 MiB dump passes half the room) |
| B4 unit blocks sent in the answer beside the table (U18-F1's fault) | `code.py` | `test_code.py -k answer_within_three_times` | 1 failed (`('office.py', 919666)`) |

Before the pooled tests started their child through `parse_fakes.py`, B1 passed and B3 failed on
the wrong assertion, because the child ran the main tree (see "The syntax tree of a large code
file").

The two changed tests in `test_parse_pool.py`, clause by clause:

- `test:memory_error` row: was `exception`, now `document_too_large`; killed by M7.
- `test_child_memory_limit__ING_103` asserts four things. Linux `rlimit_as == limit`: the assert
  is unchanged, Linux only, not runnable here; CI runs it. The allocation past the limit fails
  `ING_PARSE_FAILED`: kept, and now with the cause, on every system; killed by M1b on macOS. The
  macOS "stated gap": removed, since the gap is closed by design. The pool goes on: kept.

## Old vs new code-parser output

`codecmp.py` (scratch folder) hashes the child's answer bytes for each file. Its inputs: every
`.c`, `.h`, `.cpp` and `.sh` file in the venv; every fourth `.py`/`.pyi` file of the venv; every
`.py` under `src/` and `tests/`; small `__init__.py` files also parsed as JavaScript and Ruby (error
nodes); and 14 written edge cases (CRLF, UTF-8 and UTF-16 byte-order marks, Latin-1, undecodable
bytes, chains of comment leads with and without gaps, 300 comment lines, 500 statements, a
one-statement prelude, 41 nested classes, empty bodies, edge whitespace, error-heavy text,
decorators split by a blank line). Old in the scratch worktree, new in the main tree, same files:
**1,573 results, 0 differ**.

## Commands run (Python 3.13 unless stated)

Final runs, after the syntax bound:

| Command | Result |
|---|---|
| `uv run ruff check` on my 13 files | All checks passed (exit 0) |
| `uv run ruff format --check` on my 13 files | 13 files already formatted (exit 0) |
| `timeout 900 uv run pytest --suite pipeline -q` | 1812 passed in 41.57 s (exit 0) |
| `timeout 600 uv run pytest --serial --suite pipeline -q` | 4 passed, 4064 deselected (exit 0) |
| `uv run --isolated --python 3.12 pytest -q -p no:randomly` on `test_parse_child.py`, `test_html.py`, `test_code.py`, `test_codechunk.py`, `test_parse_memory.py`, `test_parse_pool.py`, `test_child_causes.py`, `test_epub.py`, `test_rtf.py`, `test_office.py` | 452 passed (exit 0) |
| `uv run pytest -n 0 ... --durations` on the new tests | Over 1 s, all marked `slow`: `holds_little` 3.1 s, `follows_the_input` 1.24 s, HTML `linear_time` 1.17 s, `ready_pid` 1.10 s. The pooled bound tests (`at_the_syntax_bound` 0.41 s, U18-F1's 0.63 s) start a child and are marked `slow`. Every unmarked new test is at most 0.39 s |
| `uv run pytest tests/docs/test_publishable.py -n 0 -q` (after this file) | 167 passed (exit 0) |

Before the bound, the same `pipeline` run gave 1 failed (U18-F1's test), 1805 passed. One run
during the batch also failed 30 Office tests while another agent was editing `office.py`; HEAD's
Office tests with my source passed (181 passed, scratch worktree).

Other agents work in this tree, so I ran my suites only, not the whole tree.

## Deviations and assumptions

1. **The parent samples, not the child's watchdog** (accepted by the coordinator, 2026-12-20).
   The owner's decision says "on macOS the watchdog thread samples the process's memory with
   psutil"; the brief says "e.g.". A thread in
   the child needs the GIL, and a parser in one long C call holds it while it allocates (`json`'s
   decoder building millions of lists, `tree-sitter`'s parse). So the waiting caller in the parent
   samples, through the same `psutil`, on all three systems. That is one mechanism, not a macOS
   one. The child's watchdog, group kill and alarm are unchanged.
2. **"Plus the input"** is read as plus the input file's size, once (the bytes the child holds).
   A parse's own growth beyond that must fit the room.
3. **The room counts from the request's start**, not from the child's start. Memory a child keeps
   from an earlier request is not this document's; recycling at 128 MiB bounds what this lets
   through.
4. **Resident memory (RSS)** on every system. On macOS it can read low under memory pressure
   (compressed pages). On Windows it is the working set, while the job object counts commit.
5. **The multiple is 8, not the review's example of 4.** At 4, honest documents with an answer
   near the cap fail: the 4.47 MiB xlsx sheet (445 MiB) and the 16 MiB PDF (359 MiB).
6. **`document_too_large` is now also the pool's cause**, and the child's for a `MemoryError`. The
   spec lists it for Office parsers only (see the draft below).
7. **The ready frame's pid is checked** against the child's tree. This is new: a child naming
   another process would otherwise leave its own memory unwatched.
8. The plan's Task 16 text still says "on macOS the test asserts the stated gap". It is a finished
   task's text, so I left it; the coordinator decides whether the plan needs a line.

## Draft for spec 03 (not edited here)

- **Section 12, step 1** (before "Parse with the file's grammar"): "A file of more than 2 MiB
  `[CAL]` (`SYNTAX_MAX_BYTES`) is not parsed with its grammar: its syntax tree would take up to
  some 550 bytes a byte of input. It uses the fallback (ING-243), and the parse carries the
  warning `syntax_too_large`; the file block's `grammar` and `error_fraction` are null. A file
  flagged generated (ING-245) or with no grammar (ING-246) is reported as such first."
- **ING-243**: "Fallback for unsupported languages, failed parses, error-heavy files and files
  over the syntax bound (section 12, step 1): ..."
- **ING-105**: no change in wording; the code parser's revision is now 2.

- **ING-103, the invariant** (replacing the U17-S1 sentence "a parse's memory for its output
  stays within a small multiple of the cap"): "A parse's memory stays within a multiple of the
  answer cap plus its input's size, for every parser and setting."
- **Parse limits table, a new row "Parse memory"**: "While a request runs, the pool samples the
  resident memory of the parse child's interpreter every 10 ms `[CAL]`, on every system. A parse
  that grows it past 8 times `ANSWER_LIMIT_BYTES` (512 MiB `[CAL]`) plus the input file's size,
  counted from the child's memory when the request was sent, is stopped there and fails
  `ING_PARSE_FAILED`, cause `document_too_large`. A child holding more than 128 MiB `[CAL]` above
  its memory when it started is replaced before its next request. A static limit (2 GiB `[CAL]`:
  the address space on Linux, the job object's commit on Windows) stays as a backstop for one
  allocation faster than the sampling; a `MemoryError` there fails the same way. macOS has the
  sampled limit alone."
- **Parser causes table**: `document_too_large` raised by "Office parsers; any parse at the memory
  limit (the pool, or the child for a `MemoryError`)".

## Proposed CH rows (for the coordinator; I edited no living document)

| Files | Change | Why |
|---|---|---|
| `docs/specs/03-*.md` (ING-103 parse limits, causes table) | The parse memory limit: sampled on every system, `8 x cap + input`, the held-memory recycle, the static backstop; `document_too_large` for memory; the invariant restated as "cap plus input" | Owner, 2026-12-19 (U17-T2, `docs/plans/reviews/m1-p2-u17.md`) |
| `docs/specs/03-*.md` section 12 step 1 and ING-243 | The syntax bound: a code file over 2 MiB `[CAL]` takes the fallback, with the warning `syntax_too_large` | Owner, 2026-12-20 (U17-T2, option (a)) |

## Not completed

- The overshoot bound (10 ms of allocation) is measured and documented but not asserted: the
  spec states no bound. The stop at detection is asserted by counting the fake's pieces.
- The 1,573-parse comparison was not repeated after the bound: none of those files is over
  2 MiB, and below the bound the parser runs the code that was compared.
