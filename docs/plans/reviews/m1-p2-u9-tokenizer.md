# M1 P2 U9 review: sizing tokenizer fixed at corpus creation

| | |
|---|---|
| Unit | U9 of `docs/plans/2026-12-10-m1-p2-ingestion.md`: Task 13 (commit e927446), plus the `create_corpus` keyword line in `storage/protocols.py` (commit eb821ba) |
| Report | `docs/plans/reports/m1-p2-task-13.md` |
| Requirements | MOD-075 (spec 09), MST-127 (spec 00), CFG-037, COR-003, MST-100, MST-101, MST-201, API-034, ING-202, spec 03 section 11 step 1, D-112 |
| Result | 0 blocker, 1 must-fix (major), 3 should-fix (major or minor), 3 minor; the three spec questions are answered in the last section |

Probes ran on macOS with Python 3.13: eight probe tests and one fix-check test under
`tests/_review_u9/` (deleted afterwards), and one scratch worktree at HEAD for eight planted
faults (removed afterwards). Baseline in the worktree: `tests/models/test_sizing.py` 24 passed.
No project file was changed.

## U9-F1: the count obeys the truncation and padding settings stored in `tokenizer.json`, so a long text counts as at most `max_length`

| Field | Content |
|---|---|
| ID | U9-F1 |
| Severity | major (must-fix) |
| Status | confirmed (mechanism); how many real model files carry the setting is unverified, see Evidence |
| Requirement | MOD-075, MST-127, spec 03 section 11 step 1 ("Count tokens with the corpus's sizing tokenizer"), ING-202 ("No chunk exceeds `ingest.chunk.max_tokens` as counted by the sizing tokenizer") |
| Where | `src/retrellysrag/models/sizing.py:94-100` (`_FileTokenizer.count`) and `:146-148` (`_load`: `Tokenizer.from_buffer(data)` keeps whatever `truncation` and `padding` the file declares) |
| Scenario | A `tokenizer.json` that has `"truncation": {"max_length": 512, ...}`, as many encoder models ship (the file written by the model's own `enable_truncation`). `encode(text, add_special_tokens=False)` truncates to `max_length`, so `count` of a 5,000-token paragraph returns 512 and `count` of a 100-word text under `max_length=3` returns 3. The chunker (Task 24) sees no atom above the hard maximum `ingest.chunk.max_tokens` (512 by default), so step 6 (oversize atoms) never runs and ING-202 holds vacuously: chunks of any size are produced. A file with `"padding": {"strategy": {"Fixed": 16}, ...}` makes `count("hello hello")` return 16 |
| Evidence | Probe: a word-level tokenizer saved with `enable_truncation(max_length=3)`; after `fix_sizing_tokenizer` and `open_sizing_tokenizer`, `count("hello " * 100)` printed 3 (expected 100). With `enable_padding(length=16)`, `count("hello hello")` printed 16 (expected 2). A second probe shows `no_truncation()` and `no_padding()` on the loaded `Tokenizer` give 100 and 2. The shipped test fixture sets neither, so no test sees it. That real model files carry truncation (sentence-transformers style `tokenizer.json`) is from my knowledge of those files, not checked here (rule 8: no download); settle it by reading the default embedder's `tokenizer.json` when P3 downloads it |
| Suggested fix | In `_load`, call `no_truncation()` and `no_padding()` on the loaded tokenizer before returning it. Exit test: `test_count_ignores_the_files_truncation_and_padding__MOD_075`: a fixture saved with `enable_truncation(max_length=3)` and `enable_padding(length=16)` counts `"hello " * 100` as 100 and `"hello hello"` as 2; it fails when either call is removed |

## U9-F2: a bad tokenizer name from a caller is a `ValueError`, not an error with a code

| Field | Content |
|---|---|
| ID | U9-F2 |
| Severity | major (should-fix) |
| Status | confirmed |
| Requirement | MST-100 (every error returned to a caller has a code, message, `retryable`, `hint`); spec 10 `corpus_create` parameter `tokenizer` (line 369: "Becomes `ingest.chunk.tokenizer`, fixed for life"); lessons rule "errors take the wrong class" (`rules/python.md`) |
| Where | `src/retrellysrag/models/sizing.py:157` (`fix_sizing_tokenizer` calls `_segments(name)`, which raises `ValueError`), `:104-112`; `src/retrellysrag/storage/registry.py:316` (`parse_fact(fact)` raises `ValueError`); the report's "Error classes" table calls both "a caller bug" |
| Scenario | The name comes from the user (spec 10 gives `corpus_create` a `tokenizer` string, and `ingest.chunk.tokenizer` is a configuration key). `corpus_create(tokenizer="../x")` or `"a:b"` reaches `fix_sizing_tokenizer`, which raises `ValueError`; the API layer turns an unknown exception into `API_INTERNAL_ERROR`, a bug report for what is a bad argument. The plan says P3's `corpus_create` builds the fact with `fix_sizing_tokenizer`, so nothing between catches it. Probe: `fix_sizing_tokenizer("../x", None)`, `("a:b", None)` and `("", None)` each raised `ValueError` |
| Evidence | Probe output `BADNAME '../x' ValueError` (same for `a:b` and the empty name). `corpus_create` in spec 10 declares no error for the argument |
| Suggested fix | Raise a catalogued error for a name that is not a tokenizer name from `fix_sizing_tokenizer` (`API_INVALID_PARAMETER` with `detail.parameter = "tokenizer"` is the existing code that fits; the coordinator decides) and keep `ValueError` for `create_corpus`'s fact check. Exit test: `fix_sizing_tokenizer` with a traversal name raises a `RagError` whose code is the chosen one; it fails when the `ValueError` is restored |

## U9-F3: the notice code `MOD_SIZING_CHARS4` is not in the catalogue, the notice is hand-built, and its message has no length limit

| Field | Content |
|---|---|
| ID | U9-F3 |
| Severity | major (should-fix) |
| Status | confirmed |
| Requirement | MST-201 ("Notice codes are namespaced by subsystem prefix like error codes"), MST-101 (every code has a hint; the catalogue `retrellysrag.model.errors` holds it), API-034 (messages at most 300 characters), STO-287 ("Every code ... is in the table"), spec 09 section 17 notice rows (lines 531 and 533 list `MOD_CATALOG_EXPIRED`, `MOD_TIMING_STALE`, `MOD_PRICE_STALE`, `MOD_EMBED_TRUNCATION`) |
| Where | `src/retrellysrag/models/sizing.py:56` (`NOTICE_CODE`) and `:79-90` (`chars4_notice` builds `Notice(...)` directly); `src/retrellysrag/storage/registry.py:329-330` |
| Scenario | (a) The prefix `MOD` is valid, but no entry exists: `lookup("MOD_SIZING_CHARS4")` raises `LookupError` (probe), so the catalogue tests (`test_errors.py`: four fields, 300 characters, hint names a tool) and spec 09's list never see the code, and a client that looks a code up fails. (b) `make_notice` renders through `render_message`, which cuts at 300 characters; `chars4_notice` bypasses it, so a long configured name gives a long message: a 500-character name gave a 650-character notice (probe `NOTICE len 650`). (c) `fix_sizing_tokenizer(name, None)` returns the notice with `corpus=None`, and `create_corpus(sizing_tokenizer="chars4")` then raises none, so the "says so" of MOD-075 for a named-but-absent tokenizer depends on P3 forwarding a notice that has no corpus; no test joins the two halves |
| Evidence | Probes above; `src/retrellysrag/model/errors.py:93-110` lists the codes modules and there is none for `MOD` |
| Suggested fix | Add the notice to spec 09's notice list (a `CH-NNN` row) and to a `models/codes.py` registered in `catalog()`, build it with `make_notice` (message template with a `{name}` field, so the 300-character cut applies), and have `create_corpus` take the notices of `fix_sizing_tokenizer` or document that P3 must. Exit test: `lookup("MOD_SIZING_CHARS4")` is a notice, a 500-character name gives a message of at most 300 characters, and the catalogue spec-table test covers `MOD_` |

## U9-F4: the guards of the name check are not tested, so a Windows drive-relative name or a dot segment survives their removal

| Field | Content |
|---|---|
| ID | U9-F4 |
| Severity | major (should-fix; D-112) |
| Status | confirmed |
| Requirement | Task 13 report guard table ("A name cannot leave the models directory") and Deviation 10 ("a tokenizer name with a backslash, a colon or a NUL is refused ... so no name is a drive path or a stream"); `.claude/rules/testing.md` (each guard has a test that fails when it alone is removed) |
| Where | `src/retrellysrag/models/sizing.py:58-59` (`_BAD_SEGMENT_CHARS`) and `:104-112` (`_segments`); `tests/models/test_sizing.py:228-243` |
| Scenario | On Windows `Path.joinpath("a", "C:foo")` drops the earlier parts, so a recorded fact such as `C:foo@<hash>` (an imported corpus's `corpus_meta`) would read `C:foo\tokenizer.json` outside the models directory; the colon check is the only guard (a hash must still match, so this reads a file, it does not run one). No test names a colon, a NUL, an inner `.` or a segment with a leading or trailing space |
| Evidence | Planted faults, each one line of `models/sizing.py`, run in a scratch worktree with `PYTHONPATH=<dir>/src:<dir> python -m pytest -p no:randomly -n 0 -q tests/models/test_sizing.py`; baseline `24 passed`. Every row below also gave `24 passed` (the fault survives) |

| Planted fault | Result |
|---|---|
| `_BAD_SEGMENT_CHARS` without `:` and `\x00` | 24 passed |
| `p in (".", "..")` becomes `p in ("..",)` | 24 passed |
| `or p != p.strip()` removed | 24 passed |
| `NotADirectoryError` removed from `_read`'s except | 24 passed |
| `_segments(name)` removed from `fix_sizing_tokenizer` | 24 passed (the name is caught later only by `create_corpus`'s `parse_fact`) |
| the 80-character cut of `shown` in `_missing` removed | 24 passed |
| `re.DOTALL` of `_FACT` removed | 24 passed |

The report's own faults (`(".", "..")` to `(".",)`, add_special_tokens, the hash line) do fail, as it states; I confirmed `add_special_tokens=False` to `True` fails.

| Field | Content |
|---|---|
| Suggested fix | Add cases to the parametrised invalid-fact test: `a:b`, `C:foo`, a NUL, `a/./b`, ` a`, `a `, a name with a newline; a test that a file in place of the name folder is `absent`; a test of `fix_sizing_tokenizer` with a traversal name; a test that a 1,000-character name gives a message of at most 300 characters. Each fails with its one-line fault above |

## U9-F5: a name longer than the file system allows escapes as a raw `OSError` carrying the path

| Field | Content |
|---|---|
| ID | U9-F5 |
| Severity | minor |
| Status | confirmed |
| Requirement | MOD-075, spec 03 section 11 step 1 (an unusable recorded tokenizer refuses with `ING_TOKENIZER_MISSING`), API-034 (messages carry no path), CLAUDE.md rule 10 |
| Where | `src/retrellysrag/models/sizing.py:104-112` (no length limit), `:132-136` (`_read` allows three error types only) |
| Scenario | A fact imported from another machine has a name segment of 300 characters. `open_sizing_tokenizer` builds the path and `read_bytes` raises `OSError: [Errno 63] File name too long: '<absolute models path>/xxxx...'`. It is neither `invalid_fact` nor `absent`, so the job fails with an internal error whose text carries the absolute path of the user's models directory. (On Windows a long full path gives `FileNotFoundError`, which reads as `absent`; fine.) |
| Evidence | Probe `open_sizing_tokenizer("x" * 300 + "@" + "0" * 64, models_dir=tmp)` raised `OSError [Errno 63]` with the temporary path in its message |
| Suggested fix | Refuse a segment over 255 bytes (UTF-8) and a whole name over a stated limit in `_segments` as `invalid_fact`. Exit test: the 300-character name gives `ING_TOKENIZER_MISSING` with reason `invalid_fact`; it fails when the limit is removed |

## U9-F6: smaller defects of the error text and the load

| Field | Content |
|---|---|
| ID | U9-F6 |
| Severity | minor |
| Status | confirmed (a, b); unverified (c) |
| Requirement | MST-100, MOD-075 |
| Where | `src/retrellysrag/models/sizing.py:63` (`_FACT` with `re.DOTALL`), `:123-136` (`_missing`), `:146-148` (`_load`), `:181-186` and `:164-168` (`except Exception`) |
| Scenario | (a) For `invalid_fact` the message still says "Download its original tokenizer.json into the '../escape' folder of the models directory": it tells the user to put a file at the traversal path it refused. (b) A name may hold a newline or control character (`DOTALL`, no control-character check); the probe message was `'a\nb' ... into the 'a\nb' folder`, which goes into error text and the notice. (c) `except Exception` around `from_buffer` also catches `MemoryError`, so an out-of-memory load of a very large file becomes `ING_TOKENIZER_MISSING` (`unreadable`, not retryable) instead of propagating; I did not construct a file large enough to try |
| Evidence | Probes `NEWLINE` and the traversal fact in the test file; reading of the code for (c) |
| Suggested fix | Give `invalid_fact` its own message and hint (no download instruction); refuse control characters in `_segments`; re-raise `MemoryError` before the broad catch. Exit test: the message of an `invalid_fact` error does not contain "Download"; a name with `\n` is `invalid_fact` |

## U9-F7: a fact row may be missing from corpora made before this task

| Field | Content |
|---|---|
| ID | U9-F7 |
| Severity | minor |
| Status | unverified |
| Requirement | MST-127, MOD-075 |
| Where | `src/retrellysrag/storage/migrations/corpus/0002_m1.sql:216-222` (backfills `keyword_options` and `artifact_seq_high`, not `sizing_tokenizer`); `src/retrellysrag/storage/registry.py:323-330` (only `create_corpus` writes it) |
| Scenario | A corpus created by M0 code has no `sizing_tokenizer` row. Task 29's handler that reads the fact (plan line 1974) finds none: unless it treats the absence as something, it raises `KeyError`. M0 had no ingestion, so such a corpus is empty and its fact could safely be fixed to `chars4` |
| Evidence | Reading of the migration and of `create_corpus`; no M0 corpus was opened |
| Suggested fix | State in Task 29 (or backfill `chars4` in a migration, as `keyword_options` is backfilled) what a missing row means; exit test in Task 29: a corpus with no `sizing_tokenizer` row ingests with `chars4` or refuses with a code, whichever is chosen |

## The three spec questions

**1. The notice code.** The code's prefix is valid (MST-201: notice codes use the subsystem prefix like
error codes), so the name `MOD_SIZING_CHARS4` is acceptable. What the spec requires is that it be
catalogued: MST-101 puts every code, with a hint, in the catalogue, and spec 09 lists its notices by
code (lines 531 and 533). It should become a catalogue entry (kind `notice`) in a `models/codes.py`, a
row in spec 09's notice list and a `CH-NNN` row, built with `make_notice` (U9-F3). It does not need
the owner: it is a code addition inside MOD-075, not a decision change. The ING-006 notice is
`MOD_EMBED_TRUNCATION`, a different case, as the report says.

**2. An unloadable file on disk at creation raises `ING_TOKENIZER_MISSING` (`unreadable`).** I agree
with refusing. MOD-075 says "not on disk" gives `chars4`; a corrupt file is outside that text, and the
other two choices are worse: recording `<name>@<hash>` of a file that can never load, or recording
`chars4` for the life of the corpus (COR-003) because of a damaged download. Two things need
writing: the clause goes into MOD-075 and spec 03 section 11 step 1, and `corpus_create` in spec 10
(line 362) lists `ING_TOKENIZER_MISSING` among its errors (today it lists none for the tokenizer). The
hint of the catalogue entry ("Download the sizing tokenizer the corpus names, then run the job again")
fits a re-download; `corpus_create` is not a job, so "run the job again" should read for that case.

**3. `chars4` rounds up.** Agreed, and it needs to be written down: spec 03 section 11 step 1 says
"characters divided by 4" with no rounding, and the rounding changes chunk boundaries for every
`chars4` corpus, while the chunk fingerprint carries only the id `chars4` (D-114) and the chunker
version. Put "rounded up, counted in code points" into step 1 so a later change is a versioned one,
and keep the golden values of `test_creation_without_tokenizer_file_fixes_chars4__MOD_075` (`""` 0,
`"a"` 1, `"abcd"` 1, `"abcde"` 2); the planted fault `(len(text) + 3) // 4` to `len(text) // 4` fails
that test, as the report says.

**Special tokens.** `count` leaves them out (`add_special_tokens=False`). That is the right reading
of "tokens of the text", and the test fails when it is reversed (confirmed). But an embedder's limit
includes `[CLS]` and `[SEP]`, so a chunk at the hard maximum 512 can embed as 514 tokens and be flagged
`truncated` (MOD-154). Say in spec 03 step 1 that counts exclude special tokens, and have P3's
`max_input_tokens` check subtract them.

## Checked and found sound

- `Tokenizer.from_buffer` on the very bytes that were hashed: right; it removes the check-then-load
  race, and is offline (the library's `from_pretrained`, tried with the Python socket patched, reaches
  the patched `socket.create_connection` through Python code, so the socket test would catch it).
  The deviation from the plan's "`from_file` only" is sound and should be written into the plan's
  dependency row.
- `tokenizers` is imported only when a file is loaded: a fresh interpreter importing
  `retrellysrag.models.sizing` and `retrellysrag.storage.registry` has not loaded it. Nothing under
  `src/` or `tools/` imports `huggingface_hub` or calls `from_pretrained`; `huggingface_hub` is not
  loaded by `from tokenizers import Tokenizer`.
- Layout `<models_dir>/<name>/tokenizer.json`: consistent between `fix_sizing_tokenizer`'s name check,
  `tokenizer_path` and `open_sizing_tokenizer`; the `../escape` and absolute and empty-segment cases
  are refused (the report's own tests, and the `".."` fault fails).
- The fact cannot change after creation through the API: the fact is written in the one creation
  transaction; a second `create_corpus` gives `COR_ID_EXISTS`, `settings.set` and `unset` give
  `COR_KEY_FIXED` (tested, P1's guards). There is no schema trigger on the row; that is outside this
  task, as in spec 02.
- `create_corpus` order: the fact is checked before the id lookup and before any directory exists
  (tested; the `parse_fact` fault fails). The protocol line in `protocols.py` matches the
  implementation's keyword-only signature and default; there is one implementation of `Registry`.
- Error classes at the boundary: only `FileNotFoundError`, `NotADirectoryError` and
  `IsADirectoryError` mean absent; `PermissionError` propagates (the `except OSError` fault fails).
  A real library error (`{"model": 1}`) is used for `unreadable`. A hash mismatch never falls back to
  `chars4`.
- The three shared test files: `make_corpus` writing `chars4` keeps the STO-017 template-layout check
  whole; `INSERT OR REPLACE` in the CFG-037 test still proves the corpus layer shows the stored value
  read-only (it replaces the creation row with `tok-a`, and the test then asserts `tok-a` is shown);
  draining `pending_notices()` in the API-036 test leaves its own once-per-session assertions intact.
  `corpus_meta` has no guard trigger, so the REPLACE form breaks no rule of `python.md`.
- Test cost and isolation: 24 items, 0.3 s, no marker needed; nothing uses a fixed port, a shared
  file name, or leaves an environment change (`monkeypatch` throughout, with `HF_` keys removed and
  restored).
- Test value of the other planted faults: `add_special_tokens`, the hash check line, the
  `chars4` rounding, the notice's `corpus` argument and name, the `parse_fact` call, and the fact
  row constant each fail a test (report table; I re-ran the first).
- Report: 15 functions and 24 items match the file; the table of planted faults gives the fault and
  the result for each guard.

## Re-review of FB-U9

| | |
|---|---|
| Unit | FB-U9 (commit ac46ac0), the fix batch for U9-F1 to F6 above |
| Result | 0 blocker; 0 must-fix; 3 should-fix (R-F1 to R-F3); 3 minor (R-F4 to R-F6). U9-F1 to F6 are fixed, each with a test that fails with its fix removed (table below) |

Method: `tests/models/test_sizing.py` and `tests/model` ran green (116 passed, `-n 0`, 0.3 s). Fourteen one-line planted faults ran in a scratch worktree at HEAD (removed afterwards; `PYTHONPATH=<dir>/src:<dir>`, `-p no:randomly -n 0 -x`), and two probe scripts and one probe test (under `tests/_review_u9fb/`, deleted) ran against the code. No project file was changed.

### The six findings: fixed, and the test that catches the fix being removed

| Finding | Fixed | Planted fault (one line of `src/`) and the first test that fails |
|---|---|---|
| U9-F1 | yes | `no_truncation()` removed: `test_count_ignores_the_files_truncation_and_padding__MOD_075[truncation]`; `no_padding()` removed: `[padding]` |
| U9-F2 | yes | `fix_sizing_tokenizer` raises `invalid_tokenizer_error(name)` (wrong `detail.parameter`): `test_a_bad_name_is_refused_at_creation_with_a_catalogued_error__MOD_075[]`; `create_corpus` re-raises: `test_create_corpus_refuses_a_malformed_fact_before_anything_is_made__MST_127` |
| U9-F3 | yes | `models_codes.CODES` left out of `catalog()`: `test_creation_without_tokenizer_file_fixes_chars4__MOD_075` (`LookupError`); `_SHOWN_CHARS` 70 to 75: `test_names_at_the_length_limits_are_absent_not_invalid__MOD_075[name0]` |
| U9-F4 | yes | control range dropped from `_BAD_SEGMENT_CHARS`: `..._refused_at_creation...[a\x00b]`; `fullmatch` to `match`: `test_a_fact_that_is_not_a_tokenizer_fact_refuses__MOD_075[...\n]` |
| U9-F5 | yes | segment limit 255 to 256: `..._refused_at_creation...[name15]`; 255 to 254: `test_names_at_the_length_limits_...[name0]`; bytes counted as characters: `[name16]` |
| U9-F6 | yes (a, b, c) | `invalid_fact` branch removed (download text back): `test_a_fact_that_is_not_a_tokenizer_fact_refuses__MOD_075[]`; `except MemoryError: raise` removed: `test_a_load_error_that_is_not_the_librarys_is_not_swallowed__MOD_075` |

One planted fault survived: whole-name limit 512 to 513 (`MAX_NAME_BYTES`), run 116 passed (R-F6).

### Answers to the questions pressed

- **The catalogued code.** `API_INVALID_PARAMETER` is right. API-033 lets every tool return it; API-013 gives it for a value outside a stated form; `tokenizer` is not in the API-018 table (the owner-checked parameters), so no owner code (`COR_VALUE_INVALID` covers `trust_tier` and `corpus_configure` `set` values only) applies. Spec 10's `corpus_create` error list does not name it, which API-033 allows. `detail.parameter` is `tokenizer` at `fix_sizing_tokenizer` (the wire name in spec 10) and `sizing_tokenizer` at `create_corpus` (a Python keyword, not a wire parameter; see R-F5). Nothing echoes the value or a path: the message is the fixed template, `detail.expected` is constant text (printed for `a:b`).
- **Catalogue acceptance.** `catalog()` merges `models.codes` with no error: the prefix `MOD` is in `PREFIXES`, there is no per-module list in `tests/model/test_errors.py`, and the catalogue tests (prefix, four fields, 300 characters and no path in the sample message, hint names a real tool, kind `notice`) all pass. The spec 09 row (line 534, CH-090) is in place. `make_notice` gives at most 300 characters for any name: `_shown` cuts to 70 and `render_message` cuts to 300.
- **The 255-byte and 512-byte limits.** They behave as the report states for names that encode in UTF-8 (bytes, not characters; `[name15]`, `[name16]`, `[name17]`). Two holes: a name that does not encode (R-F3) and the exact 512 boundary (R-F6).
- **`_FACT` `fullmatch`.** Correct and tested: `name@<hex>\n` and `name@<hex>x` are refused; `fullmatch` to `match` fails the test. Without `DOTALL` the `.` skips `\n`, and `\n` is refused by the control-character check anyway.
- **`_Unloadable` narrowing.** Probed with real files: arbitrary text, empty bytes, invalid UTF-8, 100,000 nested brackets, `{"model": 1}`, NUL bytes, a Unigram `unk_id` out of range, a BPE merge naming a token that is not in the vocabulary, and a too-large added-token id all raise `ValueError` or `Exception` and map to `unreadable` (message 150 characters), at creation and at open. A corrupt JSON file therefore does not propagate as an internal error. `MemoryError` propagates (tested). One class escapes both the old and the new boundary (R-F1).

## R-F1: a tokenizer file with a bad `precompiled_charsmap` raises a Rust panic, a `BaseException`, through the `unreadable` boundary

| Field | Content |
|---|---|
| ID | R-F1 |
| Severity | should-fix (major when a worker or the server runs the open) |
| Status | confirmed |
| Requirement | MOD-075 (a file on disk that cannot be loaded refuses with `ING_TOKENIZER_MISSING`, `unreadable`; never a crash), MST-100, `.claude/rules/python.md` (an unknown error is not swallowed, but a real library error is mapped) |
| Where | `src/retrellysrag/models/sizing.py:192-203` (`_load`: `except MemoryError: raise`, then `except Exception`) |
| Scenario | A `tokenizer.json` that is valid JSON but whose normalizer is `{"type": "Precompiled", "precompiled_charsmap": "AAAA"}` (valid base64, not a charsmap). `Tokenizer.from_buffer` panics in Rust and raises `pyo3_runtime.PanicException`, whose base class is `BaseException`, not `Exception` (probe: `['PanicException', 'BaseException', 'object']`; stderr gets the panic text). `except Exception` does not catch it, so `fix_sizing_tokenizer` and `open_sizing_tokenizer` raise it to the caller. A handler of `Exception` (the tool layer's `API_INTERNAL_ERROR` mapping, a worker's job-failure handler) does not catch it either, so the job or the server thread dies instead of the corpus refusing with `ING_TOKENIZER_MISSING`. A damaged sentencepiece-style file (the kind many embedders ship) is the realistic source; the hash check does not help at creation, and at open it matches the recorded hash of the same bad file |
| Evidence | Probe script on `tokenizers` as installed: cases `precompiled_short` and `precompiled_big` both gave `PanicException` (a `BaseException`); the other malformed-model cases gave `ValueError` |
| Suggested fix | In `_load`, re-raise `MemoryError`, `KeyboardInterrupt`, `SystemExit` and `GeneratorExit`, and map every other `BaseException` (the panic) to `_Unloadable`; or catch the panic type by name. Exit test: a fixture with `{"normalizer": {"type": "Precompiled", "precompiled_charsmap": "AAAA"}}` gives `ING_TOKENIZER_MISSING` (`unreadable`) at creation and at open; it fails when the broader catch is removed. A file that loads but cannot encode (a Unigram with no `unk_id`: `from_buffer` succeeds, `encode("a b")` raises a plain `Exception`) is a smaller form of the same gap in `_FileTokenizer.count`; unverified whether a real model file can have it |

## R-F2: the 300-character limit holds for the `absent` message only; `hash_mismatch` and `invalid_fact` are over it

| Field | Content |
|---|---|
| ID | R-F2 |
| Severity | should-fix |
| Status | confirmed |
| Requirement | API-034 (messages at most 300 characters), MST-100; the batch's own claim "the 80-character cut of the name is now 70: the absent message was 314" |
| Where | `src/retrellysrag/models/sizing.py:157-191` (`_missing`; the message is built by hand, not through `render_message`); the only test of the limit with a long name is `tests/models/test_sizing.py` `test_a_long_name_is_cut_in_the_error_message__MOD_075` (reason `absent`) |
| Scenario | A recorded fact with a 200-character name and the file present with another hash: the `hash_mismatch` message is 316 characters, because `why` is 22 characters longer than the `absent` text and the name appears twice at 70 characters each (`absent` 294, `unreadable` 288, `hash_mismatch` 316). For `invalid_fact` the name is shown with `!r`: a name of 100 control characters gave a 402-character message, 100 zero-width spaces or lone surrogates gave 536 (repr escapes each to 4 to 8 characters) |
| Evidence | Probe: `_missing("n" * 200, reason)` lengths 294, 316 and 288; `open_sizing_tokenizer("\x01" * 100 + "@" + "0" * 64)` message length 402. `test_a_bad_name_in_a_recorded_fact_is_invalid_fact__MOD_075` asserts `<= 300` but only for names of at most 3 characters of escapes, and `test_names_at_the_length_limits_...` only for `absent` |
| Suggested fix | Build the messages through `render_message` (or `message[:300]` last, after the download step is the tail that matters, so cut the name to fit the budget), and cut the `invalid_fact` name after `repr`. Exit test: parametrise the long-name test over the four reasons and over `"\x01" * 100`, `"​" * 100`; each asserts `len(message) <= 300` and that `tokenizer.json` is still in the download messages. It fails when `hash_mismatch` or `!r` is left uncut |

## R-F3: a name with a lone surrogate passes the name check and fails later as a raw `UnicodeEncodeError`

| Field | Content |
|---|---|
| ID | R-F3 |
| Severity | should-fix |
| Status | confirmed |
| Requirement | MOD-075, MST-100, spec 03 section 11 step 1 (an unusable name refuses with a code), the batch's claim that `create_corpus` refuses a bad fact "before anything is made" (`registry.py:310-320`) |
| Where | `src/retrellysrag/models/sizing.py:128-140` (`len(p.encode("utf-8", "surrogatepass"))` accepts a lone surrogate); `src/retrellysrag/storage/registry.py` `create_corpus` |
| Scenario | A JSON string `"\ud800"` is accepted by `json.loads`, so a `corpus_create` `tokenizer` of `"\ud800"` or a fact `"\ud800@<64 hex>"` reaches the name check, which passes it (the `surrogatepass` error handler was chosen so the length check would not raise). Then: (1) `fix_sizing_tokenizer("\ud800", None)` returns `chars4` and a notice whose message holds the surrogate, which cannot be written as UTF-8 (probe: `json.dumps(wire, ensure_ascii=False).encode("utf-8")` raised `UnicodeEncodeError`); (2) `open_sizing_tokenizer("\ud800@<hex>", ...)` and `fix_sizing_tokenizer` with a file path raise a raw `UnicodeEncodeError` (a `ValueError`) from the path read; (3) `registry.create_corpus("alpha", sizing_tokenizer="\ud800@<hex>")` raises a raw `UnicodeEncodeError` from the database insert after the corpus directory exists, and a second `create_corpus("alpha")` then gives `COR_ID_EXISTS` while the corpus list is empty: the id is blocked by a leftover directory |
| Evidence | Probe test outputs: `RAW UnicodeEncodeError`, `DIR EXISTS True`, `NOTICE ENCODE UnicodeEncodeError`, `2nd RagError COR_ID_EXISTS`, `[]` |
| Suggested fix | In `_segments`, encode strictly (`name.encode("utf-8")`, `UnicodeEncodeError` becomes the refusal) so a name that is not valid Unicode text is refused as `invalid_fact` or `API_INVALID_PARAMETER`. Exit test: `"\ud800"` is in `BAD_NAMES` (both name tests); with `create_corpus`, the directory does not exist afterwards and `create_corpus("alpha")` succeeds; it fails when `surrogatepass` is restored. (The leftover directory after any failure between `mkdir` and the insert is a P1 storage matter; this finding only closes the input that provokes it.) |

## R-F4: the `API_INVALID_PARAMETER` `expected` text is incomplete

| Field | Content |
|---|---|
| ID | R-F4 |
| Severity | minor |
| Status | confirmed |
| Requirement | API-013 (`detail.expected` states the form), the hint "correct the parameter ... to the form in `detail.expected`" |
| Where | `src/retrellysrag/models/sizing.py:106-117` |
| Scenario | The text lists `'..'`, `'.'`, `':'`, a backslash and a control character, but not the empty part (`a//b`, a leading or trailing `/`), a leading or trailing space on a part, or the surrogate case. A caller that sends `"a//b"` or `" a"` is told a form that does not explain the refusal. No test reads `expected` |
| Suggested fix | State: parts separated by `/`, none empty, `.`, `..`, with a space at either end, or holding `:`, a backslash or a control character. Exit test: `expected` of `fix_sizing_tokenizer("a//b", None)` is non-empty and names "empty" |

## R-F5: `create_corpus` names a parameter the tool does not have

| Field | Content |
|---|---|
| ID | R-F5 |
| Severity | minor |
| Status | confirmed (the name); the path that reaches it is P3's |
| Requirement | API-013 (`detail.parameter` names a parameter of the tool), spec 10 `corpus_create` (`tokenizer`) |
| Where | `src/retrellysrag/storage/registry.py:319-322` (`invalid_tokenizer_error("sizing_tokenizer")`) |
| Scenario | If P3's `corpus_create` passes a caller string straight to `create_corpus` instead of through `fix_sizing_tokenizer`, the client is told to correct `sizing_tokenizer`, which is not a parameter of `corpus_create`. The plan has the tool build the fact with `fix_sizing_tokenizer` first, so the case is the defence in depth only |
| Suggested fix | Note in the P3 corpus-create task that the tool must call `fix_sizing_tokenizer` first, and add its exit test there (a bad `tokenizer` returns `detail.parameter == "tokenizer"` through the tool). The notice of a named-but-absent tokenizer (`fix_sizing_tokenizer` returns it with `corpus=None`) also has to be forwarded by that task: U9-F3(c) is not addressed by this batch, and no test joins the two halves |

## R-F6: the whole-name limit is not tested at its boundary

| Field | Content |
|---|---|
| ID | R-F6 |
| Severity | minor |
| Status | confirmed |
| Requirement | `.claude/rules/testing.md` (each guard has a test that fails when it alone is changed); D-112 |
| Where | `tests/models/test_sizing.py` `LONG_OK` (`255 + "/" + 255` = 511 bytes) and `BAD_NAMES` (`3 * 200` = 602 bytes) |
| Scenario | The planted fault `MAX_NAME_BYTES` 512 to 513 gave `116 passed`. No test has a name of exactly 512 bytes (allowed) or 513 (refused), so an off-by-one at the stated limit goes unseen. The limit is the batch's own choice (deviation 2, `[CAL]`) |
| Suggested fix | Add `"/".join(["x" * 255, "y" * 254, "z"])` (512 bytes) to `LONG_OK` and `"/".join(["x" * 255, "y" * 255, "z"])` (513 bytes) to `BAD_NAMES`. Both fail on the planted 512 to 513 or 512 to 511 fault |

## Checked and found sound (this pass)

- The count: with the file's truncation (3) and padding (16) the counts are 100, 2 and 101, and each setting's removal fails its own case; special tokens are still excluded.
- `API_INVALID_PARAMETER` at both entry points, non-retryable, with the form named; the bad fact refused before the id lookup and before any directory (tested for the malformed facts; R-F3 is the one input that gets past).
- `MOD_SIZING_CHARS4` registered once, no duplicate, prefix valid, kind `notice`, hint names `corpus_create` (a real tool); the catalogue tests in `tests/model` and `tests/ingest/test_codes.py` pass with it.
- `_FACT` `fullmatch`: trailing newline and trailing text refused.
- Tests cost: 77 items in 0.4 s locally, no marker needed, nothing process-wide (`monkeypatch` for the `Tokenizer` replacement, restored).
- The report's fault table: 13 of 14 rows I re-ran gave the failing test it names; the batch's claim that the whole-name faults 512 to 5120 and to 510 are killed holds (511-byte name), and 513 is the one gap (R-F6).

## Re-review of FB-U9b

| | |
|---|---|
| Unit | Fix batch FB-U9b (commit aa1dfe4), the second round on `models/sizing.py`; report `docs/plans/reports/m1-p2-task-13.md`, section "FB-U9b" |
| Requirements | MOD-075 (as edited by CH-091), MST-127, MST-100, API-013, API-034; D-112 |
| Result | 0 must-fix, 1 should-fix (FB-U9b-R1), 1 minor. R-F1 to R-F4 and R-F6 are fixed, each with a test that fails without it; invariants 1 to 8 hold for the cases listed. R-F5 stays with P3 as dispatched |

Method: macOS, Python 3.13. Probe scripts against the code (the real panic fixture, the name check,
every message length by reason); one scratch worktree at HEAD (removed afterwards) for planted
faults, each run with
`PYTHONDONTWRITEBYTECODE=1 PYTHONPATH=<dir>/src:<dir> .venv/bin/python -m pytest -p no:randomly -p no:cacheprovider -n 0 -q tests/models/test_sizing.py`
(baseline 131 passed). No project file was changed.

### The invariant table, row by row

| # | Holds | Planted fault (worktree) and result |
|---|---|---|
| 1 | yes | `_is_panic` returns False: 1 failed (the panic test); the `if not _is_panic(err)` branch made `if False` (every `BaseException` mapped): 3 failed (`KeyboardInterrupt`, `SystemExit`, `GeneratorExit`) |
| 2 | yes | `_SHOWN_CHARS` 63: 9 failed; 62 (176 + 124 = exactly 300) passes, which is right; `invalid_fact` shown as `repr(name)` uncut: 13 failed |
| 3 | yes | `detail.tokenizer` of `invalid_fact` as the uncut `repr(name)`: 4 failed |
| 4 | yes | strict encode back to `surrogatepass`: 8 failed |
| 5 | yes | `parse_fact` moved after the sub-directories are made in `create_corpus`: 2 failed |
| 6 | yes | (the panic and `unreadable` tests; no fall-back path exists in the code) |
| 7 | yes | the report's 255/256 and 512/513 rows; not re-run |
| 8 | yes, one way | every rule enforced is named; the converse fails for one rule the text and MOD-075 both name (R1) |

Pressed points:

- **`except BaseException`.** It follows `except MemoryError: raise` and `except Exception`, so
  it sees only non-`Exception` classes, and it re-raises every one but the panic: `KeyboardInterrupt`,
  `SystemExit`, `GeneratorExit` (tested) and `asyncio.CancelledError` (by the same branch). The
  match by `__module__` and `__name__` is exact on the installed `tokenizers` (the cause of the
  `_Unloadable` is `pyo3_runtime.PanicException`), and every pyo3 module shares that class, so the
  one call it guards cannot raise a look-alike. The library is not left poisoned: three panics in a
  row, then a good file loads and counts. If a later `tokenizers` turns the panic into an
  `Exception`, the test still passes and the `except Exception` branch maps it.
- **300 characters.** Worst cases probed: `absent` 274, `hash_mismatch` 296, `unreadable` 268, hint
  96, for names of 250 ASCII, 63 emoji and 170 zero-width characters; `invalid_fact` is cut after
  `repr`, so control, surrogate and zero-width names give at most the 60-character cut. Lengths are
  counted in code points, as `render_message` does.
- **Strict encoding.** One `name.encode("utf-8")` serves both length checks; `b"/"` splits the bytes
  where `"/"` splits the text (an ASCII separator), so part sizes match the parts.
- **Nothing left by `create_corpus`.** `parse_fact` runs before `_id_taken` and any directory; the
  new test walks every bad name and then creates `alpha`. Failures after `mkdir` (the database) are
  the P1 storage matter R-F3 named, unchanged.
- **`detail.tokenizer` as a cut `repr`.** Spec 03, 07, 09 and 10 do not fix the content of this
  detail; for `invalid_fact` the raw name cannot always be put on the wire, so the cut `repr` is a
  sound choice. The other three reasons keep the full (valid) name. Consistent with the docstring.

### FB-U9b-R1: C1 control characters (U+0080 to U+009F) pass the name check and are echoed raw

| Field | Content |
|---|---|
| ID | FB-U9b-R1 |
| Severity | should-fix |
| Status | confirmed |
| Requirement | MOD-075 ("none holding `\`, `:`, a control character or a lone surrogate"; CH-091), API-013 (`detail.expected` says "a control character"), API-034 (plain-language message) |
| Where | `src/retrellysrag/models/sizing.py:70` (`_BAD_SEGMENT_CHARS = [\\:\x00-\x1f\x7f]`); unchanged since U9, but invariant 8 now claims the text and the check agree |
| Scenario | `fix_sizing_tokenizer("a\x85b", None)` (NEL, a line break to `str.splitlines` and some log readers) and `fix_sizing_tokenizer("a\x9bb", None)` (CSI, the 8-bit escape introducer) are accepted: `chars4` and a notice whose message holds the raw character. The same name recorded in a fact reaches `absent`, `hash_mismatch` and `unreadable` messages raw, and becomes a folder name. Both are Unicode category `Cc`, which is what "control character" means; the caller is told such names are refused |
| Evidence | Probe: both names `ACCEPTED`, category `Cc`, notice text holds `\x85` and `\x9b` |
| Suggested fix | `_BAD_SEGMENT_CHARS = re.compile(r"[\\:\x00-\x1f\x7f-\x9f]")` |
| Exit test | `"a\x85b"` and `"a\x9bb"` in `BAD_NAMES` (creation, open and `create_corpus` tests); they fail on HEAD and pass with the fix |

### FB-U9b-R2: a file that loads but cannot count is recorded as the corpus's tokenizer for life

| Field | Content |
|---|---|
| ID | FB-U9b-R2 |
| Severity | minor |
| Status | confirmed (the behaviour); unverified that a shipped model file has the form |
| Requirement | MOD-075 ("a file on disk that cannot be loaded refuses the creation"), COR-003 (the sizing tokenizer never changes), D-037 |
| Where | `src/retrellysrag/models/sizing.py:95-98` (`_FileTokenizer.count`), `:244-262` (`fix_sizing_tokenizer` loads but never counts) |
| Scenario | The report's "Not done" names one form; there are more. Each of a Unigram with `unk_id` null, an empty Unigram, and a WordPiece, BPE or WordLevel model whose `unk_token` is not in its vocabulary loads (`from_buffer` succeeds, so creation records `<name>@<sha>`) and then raises a plain `Exception` from `count` on any text with a character outside the vocabulary. No panic and no `BaseException` was found in `count`, so a worker's per-document handler catches it (`ING_DOCUMENT_FAILED`, D-037), but the corpus keeps the counter for life and every such document fails until the 25-document streak ends the job |
| Evidence | Probe on the installed `tokenizers`: the five models above give `COUNT RAISES builtins Exception` for `"a b zz"` |
| Suggested fix | At creation, count a fixed probe text holding characters outside any small vocabulary (for example `"a Z 9 é 一"`) inside the same `_Unloadable` boundary, so such a file refuses as `unreadable`; or map an `Exception` from `count` to `ING_TOKENIZER_MISSING` (`unreadable`). Defer to the P2 close with this ID if not done now |
| Exit test | `fix_sizing_tokenizer` of a WordLevel file whose `unk_token` is missing from its vocabulary raises `ING_TOKENIZER_MISSING` (`unreadable`) |

### Checked and found sound (FB-U9b)

- The panic fixture builds the real panic on the installed library (the test's `pytest.raises(BaseException)` precondition), so the mapping test is not a stub.
- `invalid_fact` takes the name from `fact.rpartition("@")[0] or fact`, cuts it to 60 before `repr` (a huge fact is not `repr`'d whole) and again after; the message, hint and detail encode as UTF-8 for every name in `UGLY_NAMES`.
- The tests use `monkeypatch` for `Path.read_bytes` and `tokenizers.Tokenizer`, so nothing outlives a test; `tests/models/test_sizing.py` runs 131 items in about 0.55 s, no marker needed.
- No existing test was merged or deleted (the lists only gained cases), so no clause lost its test.

## Audit

| Finding | Outcome |
|---|---|
| U9-F1 to U9-F6 | Fixed now by FB-U9 (`ac46ac0`): truncation and padding off; `API_INVALID_PARAMETER` for a bad name; `MOD_SIZING_CHARS4` catalogued; the name checks tested; no raw `OSError` with a path; messages and the `except` narrowed |
| U9-F7 | Dropped: nothing has been released, so no corpus exists without the fact |
| Spec questions 1 to 3 | Clarified in specs 03, 07, 09 and 10 (CH-090, CH-091); specs approved (CH-092) |
| R-F1 to R-F4, R-F6 | Fixed by FB-U9b (`aa1dfe4`), the second round, against its invariant table |
| R-F5 | Placed in P3 with `corpus_create` (kickoff deferred findings, with its exit test) |
| FB-U9b-R1, R2 | Fixed by FB-U9c (`2cb6d61`): C1 controls refused; a file that loads but cannot count is refused at creation and open |

U9 is closed.
