# M1 P2 Task 13: sizing tokenizer

Plan: `docs/plans/2026-12-10-m1-p2-ingestion.md`, Task 13 (MOD-075, MST-127), review unit U9.
Wave 3, run beside three other agents in one tree.

## Handed-over items

None came with the dispatch beyond the file ownership. The coordinator adds the protocol line:

```python
# src/retrellysrag/storage/protocols.py, class CorpusRegistry (line 84 at HEAD)
def create_corpus(self, corpus_id: str, *, sizing_tokenizer: str | None = None) -> CorpusRecord: ...
```

`protocols.py` was not touched.

## Files

Created: `src/retrellysrag/models/__init__.py` (docstring only, imports nothing),
`src/retrellysrag/models/sizing.py`, `tests/models/test_sizing.py`.

Changed: `src/retrellysrag/storage/registry.py` (`create_corpus` keyword, validation, the fact row
in the identity transaction, the notice), and three test files the dispatch did not list, each by
one line, because the fact now exists in every created corpus (Deviations 1):
`tests/support/store_fixtures.py` (`make_corpus` writes `sizing_tokenizer = chars4`, so a template
corpus is laid out like a created one), `tests/config/test_corpus_layer.py` (the CFG-037 test
plants its `sizing_tokenizer` row with `INSERT OR REPLACE`) and `tests/api/test_envelope.py`
(the API-036 test drains the creation notices before it counts its own).

Public names of `models/sizing.py`: `SizingTokenizer`, `CHARS4`, `fix_sizing_tokenizer`,
`open_sizing_tokenizer`, `tokenizer_path`, `parse_fact`, `chars4_notice`.

## Requirements covered by passing tests

MOD-075 and MST-127. 24 test items in `tests/models/test_sizing.py` (15 functions; one is
parametrized over 10 facts). None is marked: the slowest call is 0.14 s.

| Test | Requirement |
|---|---|
| `test_creation_without_tokenizer_file_fixes_chars4__MOD_075` | MOD-075 |
| `test_creation_with_file_fixes_name_and_hash__MOD_075` | MOD-075 |
| `test_unloadable_file_at_creation_refuses_instead_of_recording__MOD_075` | MOD-075 |
| `test_fact_written_once_at_creation__MST_127` | MST-127, CFG-037, COR-003 |
| `test_create_corpus_without_keyword_fixes_chars4__MST_127` | MST-127, MOD-075 |
| `test_create_corpus_refuses_a_malformed_fact_before_anything_is_made__MST_127` | MST-127 |
| `test_create_corpus_records_an_explicit_chars4__MST_127` | MST-127 |
| `test_missing_file_refuses_with_its_name__MOD_075` | MOD-075 (absent, hash differs; ING_TOKENIZER_MISSING; no fallback) |
| `test_a_directory_in_place_of_the_file_is_absent__MOD_075` | MOD-075 |
| `test_file_with_the_recorded_hash_that_does_not_load_refuses__MOD_075` | MOD-075 (a real library error) |
| `test_unknown_read_error_is_not_swallowed__MOD_075` | the error-boundary rule |
| `test_a_fact_that_is_not_a_tokenizer_fact_refuses__MOD_075` (10 cases) | MOD-075 |
| `test_a_name_never_reaches_a_file_outside_the_models_directory__MOD_075` | MOD-075 |
| `test_tokenizer_loads_offline_with_no_socket__MOD_075` | MOD-075 (offline) |
| `test_fixture_tokenizer_is_what_the_library_reads_back__MOD_075` | fixture check: the counts come from the file |

## Red run (step 1)

Before any `src/` file existed:

```
tests/models/test_sizing.py:26: in <module>
    from retrellysrag.models.sizing import (
E   ModuleNotFoundError: No module named 'retrellysrag.models'
ERROR tests/models/test_sizing.py
```

That shows the API is new, so the behaviour was shown red a second time: with `models/sizing.py`
written and `registry.py` unchanged, `20 passed, 4 failed`:

```
FAILED test_fact_written_once_at_creation__MST_127            (TypeError: unexpected keyword argument 'sizing_tokenizer')
FAILED test_create_corpus_without_keyword_fixes_chars4__MST_127   (KeyError: 'sizing_tokenizer': corpus_meta had no such row)
FAILED test_create_corpus_refuses_a_malformed_fact_before_anything_is_made__MST_127  (TypeError, same)
FAILED test_create_corpus_records_an_explicit_chars4__MST_127     (TypeError, same)
```

The `KeyError` is the behaviour red (a corpus created with no tokenizer recorded none). After the
registry change: 24 passed.

## Guards, tests and planted faults

Each fault is one line of `src/`, run in a scratch worktree at HEAD with my files copied in, by
`PYTHONPATH=<dir>/src:<dir> .venv/bin/python -m pytest -p no:randomly -n 0 -q tests/models/test_sizing.py`
(first failure shown; the unmutated baseline there is `24 passed`). The worktree was removed after.

| Guard or branch | Test that fails when it alone is removed | Planted fault | Result |
|---|---|---|---|
| Hash of the file must equal the fact | `test_missing_file_refuses_with_its_name__MOD_075` | `if hashlib.sha256(data).hexdigest() != sha:` becomes `if False:` | failed |
| Absent file refuses | same | `raise _missing(name, "absent")` becomes `return _Chars4()` | failed |
| Never falls back to `chars4` on a changed file | same | `raise _missing(name, "hash_mismatch")` becomes `return _Chars4()` | failed |
| Only three "no file" errors mean absent; any other propagates | `test_unknown_read_error_is_not_swallowed__MOD_075` | `except (FileNotFoundError, NotADirectoryError, IsADirectoryError):` becomes `except OSError:` | failed |
| A name cannot leave the models directory | `test_a_fact_that_is_not_a_tokenizer_fact_refuses__MOD_075[../escape...]` and the traversal test | `p in (".", "..")` becomes `p in (".",)` | failed (the `../escape` case) |
| The fact is written with the identity rows | `test_fact_written_once_at_creation__MST_127` | `("sizing_tokenizer", sizing_tokenizer),` becomes `("sizing_tokenizer", CHARS4),` | failed |
| No keyword raises the notice | `test_create_corpus_without_keyword_fixes_chars4__MST_127` | the `self._notices.append(chars4_notice(...))` line becomes `pass` | failed |
| A malformed fact is refused before a directory exists | `test_create_corpus_refuses_a_malformed_fact_before_anything_is_made__MST_127` | `parse_fact(fact)` becomes `pass` | failed |
| A file that cannot load is not recorded at creation | `test_unloadable_file_at_creation_refuses_instead_of_recording__MOD_075` | `_load(data)` in `fix_sizing_tokenizer` becomes `pass` | failed |
| Offline: the loader opens no socket | `test_tokenizer_loads_offline_with_no_socket__MOD_075` | in `_load`, `__import__("socket").create_connection(("127.0.0.1", 9))` before the load | failed ("the sizing tokenizer opened a socket"); the first version of the test failed on this fault for the wrong reason (it created the fact before patching the socket) and was fixed, then re-run |
| The file's own counting, no special tokens | `test_creation_with_file_fixes_name_and_hash__MOD_075` | `add_special_tokens=False` becomes `True` | failed |
| The hash is of the file | same | hash of `name.encode()` | failed |
| `chars4` counts characters / 4, rounded up | `test_creation_without_tokenizer_file_fixes_chars4__MOD_075` | `(len(text) + 3) // 4` becomes `len(text) // 4` | failed |
| The notice names the tokenizer | same | name replaced by `'x'` | failed |

"Written once": the fact is written in the one creation transaction and in no other place of
`src/` (checked by search: `sizing_tokenizer` appears in `registry.py` once for the row, and in
`config/` and `storage/settings.py` only for reading). The test shows the three ways a later
call could change it are refused: a second `create_corpus` (`COR_ID_EXISTS`), `settings.set` and
`settings.unset` (`COR_KEY_FIXED`). Those refusals are P1's guards, with P1's own tests; I did
not plant a fault in them, so the planted-fault evidence for "written once" is the table row for
the fact row above. Say so plainly.

## Error classes (`models/sizing.py`)

| Error | Class |
|---|---|
| File absent, a directory in its place, hash differs, hash right but the library cannot load it, or a fact that is not `chars4` or `<name>@<64 lowercase hex>` (a name that would leave the models directory included) | `ING_TOKENIZER_MISSING`, `detail.reason` is `absent`, `hash_mismatch`, `unreadable` or `invalid_fact`; not retryable (the catalog entry); the run is refused; never `chars4` |
| `PermissionError` or any other `OSError` reading the file | propagates unchanged (tested) |
| A text that is not a fact given to `create_corpus` | `ValueError` before anything is created (a caller bug, not a user error: P3's `corpus_create` builds the fact with `fix_sizing_tokenizer`) |

## Commands and results (Python 3.13.18)

- `uv run pytest tests/models/test_sizing.py -n 0 -p no:randomly -q`: 24 passed (0.3 s).
- `uv run pytest --suite pipeline --suite storage-core -q`: 1426 passed, 1 failed on the first run
  (`tests/storage/test_template_db.py::test_a_template_corpus_is_laid_out_like_a_created_one__STO_017`,
  caused by this task: Deviations 1); fixed in `store_fixtures.py`.
- `uv run pytest -q` (all suites, parallel): after that fix, 2 failed (`test_envelope` API-036 and
  `test_corpus_layer` CFG-037, both this task's side effect, fixed by one line each), then
  `2820 passed` (79 s). One intermediate run showed 25 failures and one collection error in
  other agents' files (`tests/storage/test_reembed_marks.py`, `tests/ingest/test_roots.py`, the
  `VectorIndex` contract) while their work was half written; the next run was clean. I did not
  touch those files.
- `uv run pytest --serial -q`: 9 passed.
- `uv run ruff check`: All checks passed. `uv run ruff format --check` on my files and the three
  changed test files: already formatted.
- `uv run pytest tests/docs/test_publishable.py -n 0 -q`: 167 passed, run after the last file was written.
  summary in the hand-back (run after the last file was written).
- Not run: Python 3.12 (the coordinator's), CI.

## Deviations and assumptions

1. **Three test files outside the dispatch list were changed by one line each.** `create_corpus`
   now records `sizing_tokenizer` in every corpus, so (a) `make_corpus` ("what `create_corpus`
   makes", its docstring) had to write the same row or STO-017's template-layout test fails;
   (b) the CFG-037 test planted the same row into a `make_corpus` corpus and hit a UNIQUE
   violation; (c) the API-036 test counts the notices of a tool call and now also saw the
   `MOD_SIZING_CHARS4` notices of its two `create_corpus` calls. Each is the smallest change
   that keeps the test's requirement. The alternative for (a), leaving `make_corpus` alone and
   weakening the template-layout test, would have dropped a clause of it. Every other
   `create_corpus("x")` call in the tree (71) now also raises that notice once; nothing else
   failed.
2. **`Tokenizer.from_buffer` on the hashed bytes, not `Tokenizer.from_file`** (plan: "`from_file`
   only"). Both read a local file and neither touches the network. Loading the bytes that were
   hashed means the file cannot change between the hash check and the load. The offline test
   covers it either way. If a later scan insists on `from_file`, it is a one-line change that
   reopens that race.
3. **Where the file is** (the plan names no layout): `<models_dir>/<name>/tokenizer.json`, the
   name's `/` separating folders (`tokenizer_path`). Spec 03 section 11 says "`tokenizers` file
   shipped with the model" and the plan's `open_sizing_tokenizer(fact, *, models_dir)` takes a
   directory. P3 downloads into the same place with the same helper.
4. **`chars4` rounds up**: `(len(text) + 3) // 4`. Spec 03 section 11 says "characters divided
   by 4" and the plan gives only `"abcdefgh"` is 2. Rounding up never sizes a text below the
   limit it exceeds and never counts a non-empty text as 0 tokens. The chunker (Task 24) takes
   its counts from this class.
5. **The notice code is `MOD_SIZING_CHARS4`.** MOD-075 says the corpus "says so", and ING-006's
   notice is a different one. No spec names a code, and no codes module holds a `MOD_` notice yet
   (`MOD_EMBED_TRUNCATION` is not catalogued either). The notice is built as a `Notice` directly
   (`make_notice` needs a catalog entry), so it is on the wire with a code `lookup` does not know.
   Spec question 1.
6. **A file that is on disk but cannot be loaded at creation raises `ING_TOKENIZER_MISSING`
   (`unreadable`)**, rather than recording `chars4` (spec: "If that tokenizer's file is not on
   disk at creation, the corpus is created with `chars4`") or recording a fact that can never
   open. A broken file is not an absent one, and a `chars4` corpus is for life. Spec question 2.
7. **`except Exception` around the one `Tokenizer.from_buffer` call**: the library raises a plain
   `Exception` for a file that is not a tokenizer, so there is no narrower class to allow-list.
   It is the one broad catch, around that call alone, tested with the library's real error
   (`b'{"model": 1}'`). `rules/python.md` asks for an allow-list; this is the nearest form.
8. **`tokenizers` is imported when a file is first loaded**, not at module load, so
   `storage/registry.py` (which imports `chars4_notice`, `parse_fact`, `CHARS4` from this module)
   does not pull the library into every CLI start. The plan's "the import stays in this module"
   holds.
9. `count` leaves out the special tokens a post-processor adds: they belong to the embedder's
   input, not to the size of the text (fixture: a `[CLS] ... [SEP]` template, counts are 2 less).
10. Windows: a tokenizer name with a backslash, a colon or a NUL is refused as an invalid fact,
    so no name is a drive path or a stream. The tests use `pathlib` and `tmp_path` only; no
    platform branch is needed.

## Spec questions

1. **MOD-075 and the notice code.** "the corpus is created with the `chars4` counter ... and says
   so" names no code. I used `MOD_SIZING_CHARS4`. The coordinator may want a catalog entry in
   spec 09's list and a codes module; until then `lookup("MOD_SIZING_CHARS4")` raises.
2. **A tokenizer file that exists but is corrupt at creation** (deviation 6): refuse, or record
   `chars4`? I chose refuse.
3. **The rounding of `chars4`** (deviation 4).

## Proposed `docs/changes.md` rows

None: no plan, spec or kickoff text was changed. If the coordinator adds the two protocol lines
(`create_corpus` in `CorpusRegistry`) and a spec 09 code entry for question 1, those are theirs.

## Not completed

Nothing. `storage/protocols.py` needs the one signature above. The hand-off check of this
report's names and counts against the tree was done: 15 test functions, 24 items, 14 table rows
of faults, each fault run.

## FB-U9

Fix batch for the review `docs/plans/reviews/m1-p2-u9-tokenizer.md`. U9-F7 was dropped by the
coordinator and is not touched. No commit, no spec edit.

### What changed

| Finding | Change | Test (all in `tests/models/test_sizing.py`) |
|---|---|---|
| F1 | `_load` calls `no_truncation()` and `no_padding()` on the loaded tokenizer; `write_tokenizer` takes `truncation=` and `padding=` to save a fixture with each | `test_count_ignores_the_files_truncation_and_padding__MOD_075` (cases `truncation`, `padding`, `both`: 100 and 2 and 101 where the file would give 3, 16 and 3) |
| F2 | `fix_sizing_tokenizer` raises `API_INVALID_PARAMETER` (`detail.parameter` `tokenizer`) for a bad name; `create_corpus` raises it (`sizing_tokenizer`) for a bad fact, before anything is made. Built by `models.sizing.invalid_tokenizer_error`; the value is not echoed. No new code was needed: spec 10 names no error for `corpus_create`'s `tokenizer` and this is the catalogued code of a bad argument | `test_a_bad_name_is_refused_at_creation_with_a_catalogued_error__MOD_075` (18 names); `test_create_corpus_refuses_a_malformed_fact_before_anything_is_made__MST_127` (now `RagError`) |
| F3 | New `src/retrellysrag/models/codes.py` (`MOD_SIZING_CHARS4`, notice, not retryable, template `{subject} {why}, so ...`), registered in `catalog()` (`model/errors.py`, the list only); `chars4_notice` builds with `make_notice`; the name is cut to 70 characters | `test_the_chars4_notice_is_in_the_catalogue__MST_201`, `test_the_chars4_notice_message_is_cut_to_the_limit__API_034` (1,000-character name, 500 two-byte characters, none, a normal name) |
| F4 | Tests for each of the seven faults (below); the colon case is `C:foo` | the name tests above plus `test_a_file_in_place_of_a_name_folder_is_absent__MOD_075`, `test_a_long_name_is_cut_in_the_error_message__MOD_075`, two new facts in `test_a_fact_that_is_not_a_tokenizer_fact_refuses__MOD_075` |
| F5 | A folder name over 255 UTF-8 bytes, or a whole name over 512 bytes, is refused by `_segments` (so `invalid_fact` at open, `API_INVALID_PARAMETER` at creation); 255 and 512 are allowed | `test_a_bad_name_in_a_recorded_fact_is_invalid_fact__MOD_075` (256 bytes, 128 two-byte characters, three 200-byte parts), `test_names_at_the_length_limits_are_absent_not_invalid__MOD_075` (255, 127 two-byte, 255 + 255) |
| F6 | `invalid_fact` has its own message (the recorded name in `repr`, so no raw newline) and hint, with no download instruction; control characters and DEL are refused in a name; `except Exception` is narrowed to a private `_Unloadable` raised by `_load`, and `MemoryError` propagates | `test_a_bad_name_in_a_recorded_fact_is_invalid_fact__MOD_075` (no "download" in message or hint, no newline, at most 300 characters), `test_a_load_error_that_is_not_the_librarys_is_not_swallowed__MOD_075` (`open_sizing_tokenizer` and `fix_sizing_tokenizer`) |

Also found while testing and fixed in the same lines: `_FACT` was `^...$` with `match`, and `$`
accepts a trailing newline, so `name@<hash>\n` was a valid fact. It is now `fullmatch`, and
`DOTALL` is gone (a newline in a name is refused by the control-character check; with `fullmatch`
and no `DOTALL`, the review's `DOTALL` fault can no longer be planted: removing it is not a
change, so the row is replaced by the `fullmatch` to `match` fault). Tests: two new facts, one
with a trailing newline and one with trailing text.

The 80-character cut of the name is now 70: the absent message was 314 characters with 80 (two
occurrences of the name), over the 300 of API-034; the test of the cut found it.

### Error classes at the boundary (task rule 5)

| Error | Class |
|---|---|
| A bad name or fact given by a caller | fail the call, `API_INVALID_PARAMETER`, not retryable |
| A recorded fact that is not valid, a file absent, a hash that differs, a file the library cannot load | fail the run, `ING_TOKENIZER_MISSING` with `reason` `invalid_fact`, `absent`, `hash_mismatch`, `unreadable`; not retryable; never `chars4` |
| `MemoryError`, `PermissionError`, other `OSError` | propagate unchanged |

### Red runs (before the code, on the current tree, `-n 0 -p no:randomly`)

`uv run pytest -n 0 -p no:randomly tests/models/test_sizing.py -q`: `49 failed, 27 passed`. The
failures, by reason:

- Names: `ValueError: not a tokenizer name: 'a:b'` (and `'../x'`, `''`, `'C:foo'`, `'a\x00b'`,
  `'a/./b'`, `' a'`, `'a '`, `'a/b '`) from `fix_sizing_tokenizer` and `create_corpus`, where a
  `RagError` is required; `Failed: DID NOT RAISE RagError` (6: the two 256-byte names, the
  three-part name, the newline, tab and DEL names, which `fix_sizing_tokenizer` accepted).
- Message: `AssertionError: assert 'download' not in 'the sizing ...'` for 6 invalid facts (the
  message told the user to download into the refused folder); `assert 'absent' == 'invalid_fact'`
  for the trailing-newline fact.
- Notice: `LookupError: unknown error or notice code 'MOD_SIZING_CHARS4'` (`lookup`);
  `assert 1150 <= 300` and `assert 650 <= 300` for the notice of a 1,000-character and a
  500-character name.
- Count: the three truncation and padding cases fail on the old `_load`; the red run of those
  cases is the behaviour (the count is the file's `max_length`), shown by the planted faults
  below on the new code.

Result after the code: `76 passed`.

### Planted faults (scratch worktree at HEAD, the changed files copied in, `PYTHONDONTWRITEBYTECODE=1 PYTHONPATH=<dir>/src:<dir>`, `python -m pytest -p no:randomly -n 0 -q -x tests/models/test_sizing.py`; worktree removed)

Every row was KILLED (the run failed), on the first test shown.

| Fault (one line of `src/`) | First failing test |
|---|---|
| `:` removed from `_BAD_SEGMENT_CHARS` | `..._refused_at_creation_with_a_catalogued_error[a:b]` (the `C:foo` case also) |
| control range `\x00-\x1f\x7f` removed (NUL, newline, tab, DEL) | `[a\x00b]` |
| `p in (".", "..")` to `p in ("..",)` | `[a/./b]` |
| `or p != p.strip()` removed | `[ a]` |
| `NotADirectoryError` removed from `_read` | `test_a_file_in_place_of_a_name_folder_is_absent__MOD_075` |
| the `_segments` check removed from `fix_sizing_tokenizer` | `..._catalogued_error[]` |
| the name cut (`_SHOWN_CHARS`) widened | `..._is_invalid_fact__MOD_075[name15]` (and `test_a_long_name_is_cut_in_the_error_message__MOD_075`) |
| `_FACT.fullmatch` to `_FACT.match` | `test_a_fact_that_is_not_a_tokenizer_fact_refuses__MOD_075[...\n]` |
| `no_truncation()` removed | `test_count_ignores_the_files_truncation_and_padding__MOD_075[truncation]` |
| `no_padding()` removed | `test_count_ignores_the_files_truncation_and_padding__MOD_075[padding]` |
| `except MemoryError: raise` removed | `test_a_load_error_that_is_not_the_librarys_is_not_swallowed__MOD_075` |
| segment limit 255 to 256 / to 254 | `[name15]` of the creation test / `test_names_at_the_length_limits_are_absent_not_invalid__MOD_075[name0]` |
| segment length counted in characters, not bytes | `[name16]` (128 two-byte characters) |
| whole-name limit 512 to 5120 / to 510 | `[name17]` / `..._limits_are_absent_not_invalid__MOD_075[name2]` |
| `invalid_fact` hint says download / `invalid_fact` takes the download message | `..._is_invalid_fact__MOD_075[]` / `test_a_fact_that_is_not_a_tokenizer_fact_refuses__MOD_075[]` |
| `{shown!r}` to `'{shown}'` (raw newline in the message) | `..._is_invalid_fact__MOD_075[a\x00b]` |
| the notice name not cut | `test_the_chars4_notice_message_is_cut_to_the_limit__API_034[name0]` |
| `fix_sizing_tokenizer` re-raises the `ValueError` | `..._catalogued_error[]` |
| `create_corpus` re-raises the `ValueError` | `test_create_corpus_refuses_a_malformed_fact_before_anything_is_made__MST_127` |
| `models_codes.CODES` left out of `catalog()` | `test_creation_without_tokenizer_file_fixes_chars4__MOD_075` (`LookupError`) |

The changed existing tests (`..._malformed_fact_before_anything_is_made__MST_127`, `..._is_not_a_tokenizer_fact_refuses__MOD_075`) keep their clauses and gain the rows above.

### Runs (Python 3.13)

- `uv run pytest --suite pipeline --suite storage-core --suite interfaces`: 1775 passed.
- `uv run ruff check`: all checks passed; `uv run ruff format --check`: 323 files already formatted.
- `uv run pytest` (full, parallel): 2882 passed.
- `uv run --isolated --python 3.12 pytest tests/models`: 76 passed.
- `uv run pytest tests/docs/test_publishable.py -n 0`: 1 failed, 166 passed. The failure is
  `docs/plans/reviews/m1-p2-u8-roots.md [user-path]`, a file of another agent's (U8 review), not
  mine; my files have none. `uv run pytest --serial` was not run (another agent's `tests/conftest.py`
  change is in the tree, and no test of mine is `serial`).
- Not mine and not touched: `tests/docs/test_roadmap_rules.py::test_m0_order_of_work__RDM_210`
  (spec 15 in review, per the coordinator); it passed in my full run.

### Spec text the coordinator must add

1. **Spec 09, section 17 table (line of `MOD_TIMING_STALE, MOD_PRICE_STALE, MOD_EMBED_TRUNCATION`):**
   add the row

   `| `MOD_SIZING_CHARS4` | notice: a corpus was created with no tokenizer file on disk, so it counts chunk size as characters divided by 4 for life (MOD-075) | not applicable |`

   (or add the code to the `Notices (MST-201)` row). No test parses this table: the catalogue
   entry is `src/retrellysrag/models/codes.py`. Hint of the entry: "Nothing is needed: the corpus
   counts with chars4 for its whole life. To size chunks with a tokenizer, download its
   tokenizer.json into the models directory, then make a new corpus with `corpus_create`".
2. **Spec 10, `corpus_create` errors (line 362):** add `API_INVALID_PARAMETER` (the `tokenizer`
   parameter is not a valid tokenizer name: a folder-style name of at most 512 bytes, 255 per
   part, with no empty part, `.`, `..`, `:`, backslash, control character, or leading or trailing
   space), and `ING_TOKENIZER_MISSING` (a tokenizer file that is on disk but cannot be loaded,
   from the review's question 2). `detail.parameter` is `tokenizer`; the Python API of the
   registry names its keyword `sizing_tokenizer`.
3. **Spec 09, MOD-075 and spec 03 section 11 step 1** (the review's answers, unchanged by this
   batch): a tokenizer file that is on disk but cannot be loaded refuses with
   `ING_TOKENIZER_MISSING` (`unreadable`); `chars4` is characters (code points) divided by 4,
   rounded up; the count excludes special tokens, and the file's own truncation and padding
   settings are ignored (the count is the size of the whole text).

### Deviations and assumptions

1. `create_corpus` also raises `API_INVALID_PARAMETER` (with the keyword's name) rather than the
   `ValueError` the review suggested keeping: the dispatch asked for a catalogued error from both
   entry points. `parse_fact` and `tokenizer_path` still raise `ValueError` for internal callers.
2. The limits (255 bytes a folder, 512 bytes a name) are mine; no spec states them. 255 is the
   common file-system limit; 512 is a round bound well under a path limit. `[CAL]` if the spec
   names them.
3. A name too long only for the whole path (a long models directory) still gives the file
   system's own error; not handled (outside the name's limit).
4. `MemoryError` is the one error let through; `RecursionError` from a deeply nested corrupt file
   still reads as `unreadable`.
5. Count: `tests/models/test_sizing.py` has 76 items after the batch (24 before): the two name tests have 18 cases each, the limits test 3, the truncation and padding test 3.

### Proposed `docs/changes.md` rows

None from me (no spec, plan or kickoff text changed); the coordinator's rows for the three spec
edits above are theirs.

## FB-U9b (second fix round on `models/sizing.py`; R-F1 to R-F4, R-F6)

### The invariant, written first

`models/sizing.py` keeps this for every input, and the module docstring now says it:

| # | Invariant | Cases it must hold (the earlier round that broke it, if any) |
|---|---|---|
| 1 | Each refusal has one class | `absent` (no file, a directory or a file in place of a folder), `hash_mismatch`, `unreadable` (a library `Exception`, **and the Rust panic**: R-F1), `invalid_fact` (bad name inside a recorded fact), `API_INVALID_PARAMETER` (bad name from a caller or a bad fact given to `create_corpus`). A `MemoryError`, `KeyboardInterrupt`, `SystemExit`, `GeneratorExit` or I/O error propagates |
| 2 | Every message and hint is at most 300 characters for any name (API-034) | each of the five reasons at open, `unreadable` at creation, the name refused at creation, `invalid_tokenizer_error`, the notice; names of 250 and 512 ASCII bytes, 171 zero-width characters, 63 emoji, 100 control characters, 100 zero-width, 100 lone surrogates, 600 characters, 100 quotes, 100 backslashes (FB-U9: `absent` only; `hash_mismatch` 316, `invalid_fact` up to 536: R-F2) |
| 3 | No value and no path is echoed | the message shows the name cut; a refused name only through `repr` and cut; `invalid_fact` carries the cut `repr` in `detail.tokenizer`, never the raw name (a raw lone surrogate cannot be encoded on the wire); the models directory never appears |
| 4 | A name is valid Unicode text | a lone surrogate is refused as `API_INVALID_PARAMETER` (creation) or `invalid_fact` (open) before any read of the disk (R-F3: `surrogatepass` let it through) |
| 5 | A refusal leaves nothing behind | `create_corpus` parses the fact before it takes the id or makes a directory; after each refused name the directory is absent, the corpus list is empty and a retry is not `COR_ID_EXISTS` |
| 6 | A named tokenizer never falls back to `chars4` | absent, changed, unreadable (including the panic) and invalid facts all refuse; `chars4` only when the caller named no file |
| 7 | The limits are exact | 255 bytes a part and 512 bytes in all, inclusive: 255 accepted, 256 refused, 512 accepted, 513 refused, counted in bytes (R-F6) |
| 8 | `detail.expected` names every rule enforced | parts joined by `/`, 512 and 255 bytes, valid Unicode, no empty part, `.`, `..`, leading or trailing space, `:`, backslash, control character (R-F4) |

### Fixes

- **R-F1.** `_load` maps `pyo3_runtime.PanicException` to `_Unloadable` (`unreadable`). The class cannot be imported (`import pyo3_runtime` fails), so `_is_panic` matches `type(err).__module__` and `__name__`. The handler is `except BaseException`, but it re-raises everything that is not that class (`raise`), so `KeyboardInterrupt`, `SystemExit` and `GeneratorExit` still propagate (tested).
- **R-F2.** `_SHOWN_CHARS` 70 to 60 (the longest template, `hash_mismatch`, is 176 characters plus two names: 296). The `invalid_fact` name is cut after `repr` (and `name[:60]` before it, so a huge fact is not repr'd whole). `detail.tokenizer` of `invalid_fact` is the same cut text.
- **R-F3.** `_segments` encodes the whole name strictly once; a lone surrogate is a `ValueError`, which both entry points already map. Segment sizes are taken from those bytes. `create_corpus` needed no change: it already parsed the fact before `_id_taken` and any directory; the new test proves it for the surrogate names and for every other bad name, and that a retry succeeds.
- **R-F4.** `detail.expected` is now: "a folder-style name: parts separated by '/', at most 512 bytes in all and 255 per part, of valid unicode text; no part is empty, '.' or '..', starts or ends with a space, or holds ':', a backslash or a control character".
- **R-F6.** `LONG_OK` gains a 512-byte name (`255/254/1`), a 255-byte part of 128 characters (127 two-byte characters and `x`) and `255/127 two-byte characters/z`; `BAD_NAMES` gains the 513-byte name. A new test makes the accepted names work at creation and through `create_corpus`.
- **R-F5.** No change (P3's `corpus_create`).

Other callers or paths of what changed: `_segments` is called by `tokenizer_path`, `parse_fact`, `fix_sizing_tokenizer` (tests: the open and creation name tests, the facts test); `_missing` by `open_sizing_tokenizer` (four reasons) and `fix_sizing_tokenizer` (`unreadable`); `_load` by both (the panic test covers both). `registry.create_corpus` calls `parse_fact` (the leave-nothing test). `ingest/` and `config/` do not import these names. The fix moves no failure to another case that I found: a file that loads but fails in `encode` (R-F1's smaller form) is untouched, see "Not done".

### Files

Changed: `src/retrellysrag/models/sizing.py`, `tests/models/test_sizing.py`. `src/retrellysrag/storage/registry.py` is unchanged.

### Requirement IDs covered by passing tests

MOD-075, MST-127, API-034 (messages), API-013 (`detail.expected`); `tests/models/test_sizing.py`: 131 passed (76 before this round).

### Red run (before the code, on the FB-U9 `sizing.py`)

26 failed, 105 passed. By cause:

- Lone surrogate names accepted (no `RagError` raised): `test_a_bad_name_is_refused_at_creation_with_a_catalogued_error__MOD_075[\ud800]`, `[a\udfffb]`, `[ok/\ud83d]`, and `test_a_bad_name_in_a_recorded_fact_is_invalid_fact__MOD_075` for the same three: `UnicodeEncodeError: 'utf-8' codec can't encode character '\ud800' ... surrogates not allowed`; `test_create_corpus_refuses_every_bad_name_and_leaves_nothing__MST_127`: `UnicodeEncodeError ... in position 0`.
- `detail.expected` incomplete: `test_the_expected_text_names_every_rule__MOD_075[empty:0]`, `[empty:1]`, `[space:4]`, `[space:5]`, `[unicode:11]`, `['/':12]`: `assert 'empty' in "a folder-style name of at most 512 bytes (255 per part), without '..', ..."`.
- Messages over 300: `test_every_message_is_at_most_300_characters_for_any_name__API_034[ascii250|ascii512|zero-width-171|emoji63|control100|zero-width100|surrogate100|quotes100]` (`assert 316 <= 300`, `302`, `402`, `536`) and `test_the_download_step_survives_the_cut__MOD_075[...-hash_mismatch]` for four names (`assert 316 <= 300`).
- Panic: `test_a_rust_panic_while_loading_is_unreadable__MOD_075`: `pyo3_runtime.PanicException: Precompiled: Error("Cannot parse precompiled_charsmap", ...)` raised out of `fix_sizing_tokenizer`.
- The 512/513 boundary tests passed on the old code (the limit was right; the planted faults below show they now fail on 511 and 513).

### Guards, tests and mutants

| Guard (new or changed) | Test | Mutant it fails on |
|---|---|---|
| panic matched and mapped | `test_a_rust_panic_while_loading_is_unreadable__MOD_075` | the `if not _is_panic: raise` branch becomes a bare `raise` |
| other `BaseException`s propagate | `test_a_base_exception_that_is_not_the_librarys_panic_is_not_swallowed__MOD_075` (3 classes) | `if not _is_panic(err)` becomes `if False` |
| strict encode of the name | `..._refused_at_creation...[\ud800]`, `..._is_invalid_fact...[\ud800]`, `test_create_corpus_refuses_every_bad_name_and_leaves_nothing__MST_127` | `surrogatepass` restored; the `except UnicodeEncodeError` sets `raw = b""` |
| `create_corpus` parses before it makes anything | `test_create_corpus_refuses_every_bad_name_and_leaves_nothing__MST_127`, the older malformed-fact test | `parse_fact(fact)` becomes `pass` |
| name cut 60 | `test_every_message_is_at_most_300_characters_for_any_name__API_034`, `test_the_download_step_survives_the_cut__MOD_075` | `_SHOWN_CHARS` 70 |
| `invalid_fact` cut after `repr` | the same | `repr(_shown(name))` for `_shown(repr(name[:60]))` |
| `invalid_fact` detail holds no raw name | `test_a_bad_name_in_a_recorded_fact_is_invalid_fact__MOD_075` (wire encode, length) | `detail` takes `name` |
| `expected` rules | `test_the_expected_text_names_every_rule__MOD_075` (13 rules; each bad name also gets the same `expected`) | text without `empty`, without the space rule, without `unicode`, without `512` |
| limits 255 and 512 | the name tests (255/256, 512/513), `test_names_at_the_length_limits_are_accepted_at_creation__MOD_075` | 512 to 513, 512 to 511, 255 to 256, 255 to 254, segment counted in characters |

### Planted-fault record

Scratch worktree at HEAD, the two changed files copied in, one line of `src/` changed per row, `PYTHONDONTWRITEBYTECODE=1 PYTHONPATH=<dir>/src:<dir> python -m pytest -p no:randomly -n 0 -q -x tests/models/test_sizing.py`; the worktree was removed afterwards. All 17 rows KILLED (the run failed), first failing test shown; the two surrogate rows first survived because the per-part strict encode duplicated the whole-name one, so `_segments` was reduced to one strict encode (the table above is the run after that).

| Fault | First failing test |
|---|---|
| panic branch re-raises | `test_a_rust_panic_while_loading_is_unreadable__MOD_075` |
| every `BaseException` mapped | `..._is_not_the_librarys_panic_is_not_swallowed__MOD_075[KeyboardInterrupt]` |
| `surrogatepass` restored | `..._refused_at_creation_with_a_catalogued_error__MOD_075[\ud800]` |
| `UnicodeEncodeError` swallowed | same |
| segment length in characters | `[name16]` of the creation test |
| `_SHOWN_CHARS` 70 | `test_every_message_is_at_most_300_characters_for_any_name__API_034[ascii250]` |
| `repr(_shown(name))` | same test `[zero-width-171]` |
| `expected` without `empty` / space / `unicode` / `512` | `test_the_expected_text_names_every_rule__MOD_075[empty:0]` / `[space:4]` / `[unicode:11]` / `[512:10]` |
| `MAX_NAME_BYTES` 513 / 511 | `..._refused_at_creation...[name18]` / `test_names_at_the_length_limits_are_absent_not_invalid__MOD_075[name3]` |
| `MAX_SEGMENT_BYTES` 256 / 254 | `[name15]` / `[name0]` |
| `create_corpus`: `parse_fact(fact)` to `pass` | `test_create_corpus_refuses_a_malformed_fact_before_anything_is_made__MST_127` |
| `invalid_fact` detail takes the raw name | `test_a_bad_name_in_a_recorded_fact_is_invalid_fact__MOD_075[name15]` |

No existing test was merged or deleted; the three lists in the old tests only gained cases.

### Runs

- `uv run pytest -n 0 -p no:randomly -q tests/models/test_sizing.py`: 131 passed.
- `uv run pytest --suite pipeline --suite storage-core`: 1632 passed, 2 failed, both `tests/ingest/test_codes.py` (`test_spec_parse_is_not_vacuous__ING_352`, `test_every_ingest_code_has_message_retryable_hint__ING_352`): the other batch in flight, not touched.
- `uv run pytest tests/model`: 40 passed. `uv run pytest tests/docs/test_publishable.py -n 0`: 167 passed.
- `uv run ruff check`: all checks passed; `uv run ruff format --check`: 323 files already formatted.
- `uv run --isolated --python 3.12 pytest tests/models -n 0`: 131 passed.
- Not run: the full parallel run and `--serial` (other agents' files are in the tree; the dispatch named the suites).

### Deviations and assumptions

1. `except BaseException` is present in `_load`, narrowed by re-raising anything that is not the panic class; the class is matched by module and name because it cannot be imported. A future `tokenizers` that renames the class would make the panic propagate again (the panic test would then fail, as it builds the real panic).
2. `detail.tokenizer` of `invalid_fact` is now the cut `repr` of the name, not the raw name (a raw name could hold a lone surrogate, which no wire encoding takes). The other reasons keep the full name, which is valid text of at most 512 bytes.
3. `_SHOWN_CHARS` is 60; the 296-character worst case depends on the two templates, so a longer template needs a lower number (the 512-byte ASCII name in the test is the guard).
4. The `unreadable` and `hash_mismatch` messages are tested with `Path.read_bytes` replaced (as an earlier test does) because a real 250-character path fails on Windows path limits.

### Not done

- R-F5 (deferred to P3's `corpus_create`, as dispatched).
- A file that loads but fails in `count` (a Unigram with no `unk_id`: `encode` raises) is not mapped; unverified that a real model file has it (R-F1's note).

### Proposed `docs/changes.md` rows

None: no spec, plan or kickoff text changed.

## FB-U9c

Closes FB-U9b-R1 and FB-U9b-R2 of the re-review (`docs/plans/reviews/m1-p2-u9-tokenizer.md`).

### Changes

| Item | Change |
|---|---|
| FB-U9b-R1 | `_BAD_SEGMENT_CHARS` in `src/retrellysrag/models/sizing.py` is `[\\:\x00-\x1f\x7f-\x9f]`: C1 controls are refused (MOD-075, API-013). `BAD_NAMES` in `tests/models/test_sizing.py` gains `"a\x85b"` and `"a\x9bb"`, so the creation, open (`invalid_fact`) and `create_corpus` tests cover them |
| FB-U9b-R2 | `_load` (the one call into `tokenizers`) now also switches off truncation and padding and counts a fixed probe text, `"a Z 9 é 一"`, inside its existing `try`: any `Exception` from the probe is `_Unloadable`, the library's panic class is mapped by `_is_panic`, a `MemoryError` and any other `BaseException` propagate. `fix_sizing_tokenizer` and `open_sizing_tokenizer` both go through `_load`, so both refuse with `ING_TOKENIZER_MISSING` (`unreadable`) |
| New tests | `test_a_file_that_loads_but_cannot_count_is_refused_and_never_recorded__MOD_075` (a WordLevel file whose `unk_token` is not in its vocabulary, built in the test; the test first shows that it loads and that `encode` raises); `test_a_panic_while_counting_the_probe_is_unreadable_and_an_interrupt_is_not__MOD_075` (a stand-in `Tokenizer` whose `encode` raises a class named `PanicException` in module `pyo3_runtime`, then `KeyboardInterrupt`) |

### Red run (HEAD source, new tests; scratch worktree, `-p no:randomly`)

7 failed, 130 passed: `test_a_file_that_loads_but_cannot_count_is_refused_and_never_recorded__MOD_075` (`DID NOT RAISE RagError`), `test_a_bad_name_is_refused_at_creation_with_a_catalogued_error__MOD_075[a\x85b]` and `[a\x9bb]`, `test_a_bad_name_in_a_recorded_fact_is_invalid_fact__MOD_075[a\x85b]` and `[a\x9bb]`, `test_create_corpus_refuses_every_bad_name_and_leaves_nothing__MST_127` (`DID NOT RAISE RagError`), `test_a_panic_while_counting_the_probe_is_unreadable_and_an_interrupt_is_not__MOD_075`. With the change: 137 passed.

### Planted faults (scratch worktree at HEAD with the change and the new tests copied in; each one fault, then restored)

| Fault in `src/retrellysrag/models/sizing.py` | Result |
|---|---|
| `\x7f-\x9f` back to `\x7f` | 5 failed (the four `\x85`/`\x9b` cases and the `create_corpus` test) |
| the probe `encode` line removed | 2 failed (the cannot-count test, the probe-panic test) |
| `if not _is_panic(err)` made `if True` (the panic re-raised) | 2 failed (`test_a_rust_panic_while_loading_is_unreadable__MOD_075`, the probe-panic test) |
| `if not _is_panic(err)` made `if False` (every `BaseException` mapped) | 4 failed (the three of `test_a_base_exception_that_is_not_the_librarys_panic_is_not_swallowed__MOD_075`, the probe-interrupt part) |
| `except MemoryError: raise` removed | 1 failed (`test_a_load_error_that_is_not_the_librarys_is_not_swallowed__MOD_075`) |

### Commands

- `uv run pytest tests/models tests/security`: 379 passed (Python 3.13).
- `uv run --isolated --python 3.12 pytest tests/models tests/security`: 379 passed.
- `uv run ruff check`: all checks passed. `uv run ruff format --check`: 323 files already formatted.
- `uv run pytest tests/docs/test_publishable.py -n 0`: 167 passed.
- Not run: the full tree and `--serial` (the coordinator runs them at the review unit).

### Assumptions

- The probe is one short fixed text with ASCII letters, a digit, a Latin accent and a CJK character: a vocabulary of a real model counts it; a model with no unknown-token fall-back raises on it. A file that raises only on some other text is still not caught (unverified that a shipped model has such a form).
- The panic during the probe is tested with a stand-in class, not a real panic: no real file was found that loads and then panics in `encode`. The load-time panic keeps its real-file test.
- `_load` now includes `no_truncation` and `no_padding` inside the `try` (they moved with the probe); they raise nothing on a loaded tokenizer.

### Proposed `docs/changes.md` rows

None: no spec, plan or kickoff text changed.
