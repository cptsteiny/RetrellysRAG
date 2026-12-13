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
