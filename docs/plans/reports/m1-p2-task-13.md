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
