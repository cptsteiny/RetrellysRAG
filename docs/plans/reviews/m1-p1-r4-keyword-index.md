# M1 P1 review R4: Keyword index (Task 16)

| | |
|---|---|
| Plan | `docs/plans/2026-11-29-m1-p1-storage-core.md`, Task 16; Review units row R4 |
| Commit | 1f7a808 (`storage/keyword.py`, `tests/storage/test_keyword.py`, `tests/storage/contracts/keyword_index_contract.py`, `tests/storage/test_protocols.py`, `storage/__init__.py`) |
| Report | `docs/plans/reports/m1-p1-task-16.md` |
| Reviewer | `code-reviewer`, 2026-12-01 |
| Method | Spec 02 section 6, STO-090 to STO-097, STO-108, STO-151, STO-255, STO-283, STO-320, TIR-050, TIR-051 read against the code and tests. Probes and mutations ran in a scratch worktree (`git worktree add --detach`, removed afterwards; no project file changed). SQLite 3.53.1, Python 3.13, macOS |

Result: **0 must-fix, 6 should-fix, 5 notes.** No finding changes a decision.

## Findings

### R4-F1 Two malformed FTS5 expressions escape the `ValueError` mapping, one with query text in its message

| Field | Content |
|---|---|
| ID | R4-F1 |
| Class | should-fix |
| Status | confirmed (probe) |
| Requirement | Plan Task 16: "A malformed FTS5 expression raises `ValueError` (the caller, spec 04, builds expressions)"; Global Constraints: "no document text, query text or secret in a log line"; "Error classes at boundaries" |
| Where | `src/retrellysrag/storage/keyword.py:94` (`_EXPRESSION_ERRORS`), `:427-432` (`_is_expression_error`) |
| Scenario | `search(txn, 'NEAR(a b, x)', ...)` raises `sqlite3.OperationalError: expected integer, got "x"`. A chain of 2,000 terms joined by `NOT` raises `sqlite3.OperationalError: fts5 expression tree is too large (maximum depth 256)`. Neither message starts with one of the four listed prefixes, so both pass through as database errors. The first message holds text from the expression, so a caller that logs the error logs query text. |
| Evidence | Probe over 33 expressions: 29 gave `ValueError` or rows, and these two gave `OperationalError`. Expressions built by TIR-051 (OR-joined, double-quoted terms, at most 32) reach neither form, which is why this is should-fix and not must-fix. Other callers of the public protocol can reach them. |
| Suggested fix | Add `"fts5 "` (covering `fts5 expression tree is too large`) and `"expected integer"` to the prefixes, and add both expressions to the STO-095 test. Or treat every primary `SQLITE_ERROR` from this fixed statement as an expression error, except `no such table`. |

### R4-F2 STO-092's four columns and deviation 3 are untested

| Field | Content |
|---|---|
| ID | R4-F2 |
| Class | should-fix |
| Status | confirmed (mutation) |
| Requirement | STO-092: "Match `[A-Za-z_][A-Za-z0-9_]*` in `heading`, `header`, `prefix` and `body`"; testing rule "a test must fail with its requirement broken" |
| Where | `src/retrellysrag/storage/keyword.py:287-288`; `tests/storage/test_keyword.py:260-304` |
| Scenario | Two mutations pass all 111 tests in `test_keyword.py` and `test_protocols.py`. In the first, `ident = split_identifiers(fields.body)` ignores the heading, header and prefix, so a camelCase name in a code signature (`header`) or in a heading never reaches `ident`. In the second, `split_identifiers("".join(columns))` undoes deviation 3, so heading `fooBar` and body `bazQux` produce the piece `barbaz`. Every `ident` test passes the identifier in `body` alone, and the STO-092 table calls `split_identifiers` directly. |
| Evidence | Mutation runs: `111 passed` for each mutation. |
| Suggested fix | Add an `add` test with a camelCase identifier in each of `heading`, `header` and `prefix`, each found by `ident: <piece>`. Add a case with heading `fooBar` and body `bazQux` where `ident: bar` matches and `ident: barbaz` does not. |

### R4-F3 The artifact branch of the filter is under-tested (support role, searchable)

| Field | Content |
|---|---|
| ID | R4-F3 |
| Class | should-fix |
| Status | confirmed (mutation) |
| Requirement | STO-095 (SQL filters); plan Task 16: "an artifact row ... passes when one of its `support` links names a chunk that passes" |
| Where | `src/retrellysrag/storage/keyword.py:417-423`; `tests/storage/test_keyword.py:555-577` |
| Scenario | Two mutations pass every test. In the first, dropping `AND l.role = 'support'` lets an artifact (a T5 `relation` or a community report) pass a `source_ids` filter through a `context` or `member` link to a chunk of a listed source, while its support comes from a hidden source. In the second, removing `v.searchable = 1` from the artifact branch only lets an artifact supported only by a chunk in an unsearchable version pass `searchable_only`. The STO-096 test seeds one `support` link to a searchable chunk. |
| Evidence | Mutation runs: `111 passed` for each mutation. |
| Suggested fix | Add an artifact whose only link to a passing chunk has `role = 'context'`, which must not pass a filter. Add an artifact supported only by a chunk in a `searchable = 0` version, which must not pass `KeywordFilters()`. |

### R4-F4 A malformed `keyword_rebuild` row stops every keyword write with no path that clears it

| Field | Content |
|---|---|
| ID | R4-F4 |
| Class | should-fix |
| Status | confirmed (reading); the effect on Task 21's job is unverified, since Task 21 is not built |
| Requirement | Global Constraints "Error classes at boundaries" (every boundary states retry, pause, fail or halt). The Error boundaries table covers only a **missing** `keyword_rebuild` row ("start over", STO-283, RR-7). Report deviation 7. |
| Where | `src/retrellysrag/storage/keyword.py:177-178` (raise), `:241` (`add`), `:263` (`remove`) |
| Scenario | The row exists but does not parse (a bug in Task 21's writer, or a hand edit). Every live `add` and `remove` raises `RuntimeError`. That includes every document commit and propagation (DAT-160 then fails and dead-letters each unit), every artifact turning valid or not, and every work-item acceptance by any process (STO-169). The rebuild job reads the same row through `rebuild_state`, so it fails too and never reaches the "start over" rule. Nothing deletes the row: ingestion for the corpus stops until someone edits the database. |
| Evidence | `rebuild_state` is called on every live write and raises for any parse error. No test plants a malformed row. |
| Suggested fix | Decide the class and test it. Option (a): treat a malformed row as discarded. Live writes skip the new tables and log at error, and Task 21's unit deletes the row and starts over, as for a missing row (the STO-283 discard rule). Option (b): map it to `STO_DB_CORRUPT`, which halts the corpus (STO-288) with a `doctor` path. Add the chosen row to the Error boundaries table. |

### R4-F5 The contract suite leaves out obligations the protocol itself states

| Field | Content |
|---|---|
| ID | R4-F5 |
| Class | should-fix (beyond the plan's list of seven tests; the coordinator decides) |
| Status | confirmed (reading) |
| Requirement | STO-320: "Each has a contract test suite every implementation must pass"; the `KeywordIndex` docstrings in `storage/protocols.py:445-458` (STO-255 notice, STO-094 `ValueError`); STO-094's refusal "before any statement" |
| Where | `tests/storage/contracts/keyword_index_contract.py:116-131` and the suite as a whole |
| Scenario | A second backend could pass the contract while it (1) returns rows and no `STO_KEYWORD_REBUILDING` while a migration rebuild is pending, (2) accepts `js` in `trigram_search`, or (3) raises its own error for a malformed expression. P4's keyword leg relies on all three. `test_contract_returns_no_third_party_types__STO_320` checks the element type of `trigram_search` vacuously: the binding's recorded options say trigram off, so the list is always `[]`. |
| Evidence | The contract has 7 tests, the plan's list exactly. None calls `available` with a pending row, the refusal or a malformed expression. `trigram_search(txn, "alp")` returns `[]` under `NEW_CORPUS_OPTIONS`. |
| Suggested fix | Add contract tests for the refusal (`ValueError`) and for a malformed expression (`ValueError`). Add a binding fixture that marks the corpus pending (for the default, plant `keyword_rebuild_pending`) and test `available` and the notice. Either enable trigram in a fixture so the type check sees an element, or drop that line. |

### R4-F6 The delete-order focus has no test, and docsize assertions cannot see a corrupt trigram delete

| Field | Content |
|---|---|
| ID | R4-F6 |
| Class | should-fix (test only; the behaviour is right) |
| Status | confirmed (probe) |
| Requirement | STO-094: "A row is deleted with FTS5's `delete` command, which needs the old text, so the delete runs before the chunk row is deleted"; Review unit R4 focus "a wrong delete order leaves an external-content index that only a rebuild repairs"; report deviation 6 ("This path has no test") |
| Where | `src/retrellysrag/storage/keyword.py:312-319`; `tests/storage/test_keyword.py:355`, `:494-500` |
| Scenario | Tasks 19 and 20 order their calls by this rule. Calling `remove` after deleting the chunk row in the same transaction is exactly the mistake the rule guards against, and no test pins the loud failure. The STO-094 test's "no stale match" (`trigram(...) == five`) would also pass if the trigram delete were skipped or passed the wrong text, because the `chunk_fts` and `chunks` joins in `TRIGRAM_SEARCH_SQL` hide stale index entries. The `*_docsize` equality checks also cannot see a delete given the wrong text. |
| Evidence | Probe 1: deleting the chunk row, then `remove` with trigram on, raises `RuntimeError` ("has no chunks row") and rolls back, leaving both rows intact (correct). Probe 2, on a bare external-content trigram table: a `delete` with the wrong text leaves `LIKE '%SONDecode%'` still returning the deleted rowid. `INSERT INTO t(t, rank) VALUES('integrity-check', 1)` raises `database disk image is malformed`, while the index-only `integrity-check` (no rank) passes. |
| Suggested fix | Add a test in which `remove` after the chunk row is deleted raises `RuntimeError` and leaves `chunk_fts` and `chunk_trgm` unchanged. After the removes in the STO-093, STO-094 and STO-283 tests, run `INSERT INTO chunk_trgm(chunk_trgm, rank) VALUES('integrity-check', 1)` (and the same on `chunk_trgm_new`), which checks the index against `chunks`. |

### R4-F7 `trigram_search` answers while `keyword_rebuild_pending` exists

| Field | Content |
|---|---|
| ID | R4-F7 |
| Class | note |
| Status | confirmed (probe) |
| Requirement | STO-255: "Lexical search is unavailable while the row exists"; spec 02 open point 18 (no consumer of `trigram_search` yet) |
| Where | `src/retrellysrag/storage/keyword.py:358-383` |
| Scenario | With trigram on and the row present, `search` returns `[]` with the notice, while `trigram_search("SONDecode")` returns `[1]`. |
| Evidence | Probe: `pending trigram: [1] search: []`. |
| Suggested fix | Settle it with open point 18: either `trigram_search` returns `[]` while `available` is false, or the spec states that substring lookup is outside STO-255. No change is needed before a consumer exists. |

### R4-F8 The rebuild tables and the rebuild row take their options from two inputs

| Field | Content |
|---|---|
| ID | R4-F8 |
| Class | note (for Task 21) |
| Status | confirmed (probe) |
| Requirement | STO-283 (the first unit creates the tables and writes the row in one transaction); plan Task 16 (`create_rebuild_tables(txn, options: KeywordOptions)`; the row's `lexical` is Task 21's) |
| Where | `src/retrellysrag/storage/keyword.py:181-189`, `:241-245`, `:296` |
| Scenario | Task 21's first unit calls `create_rebuild_tables` with `trigram=False` but writes a row with `options.trigram = true`, or the reverse. Every live `add` of a chunk in the dual-write range then raises `sqlite3.OperationalError: no such table: chunk_trgm_new`, so every document commit fails while the row exists. |
| Evidence | Probe: planted mismatch, then `add(live)` of chunk 3 gives `no such table: chunk_trgm_new`. |
| Suggested fix | In Task 21, build both from one value: pass the row's `RebuildOptions` to `create_rebuild_tables`, or derive the `KeywordOptions` from the row in the same function. Add a test that the row's `trigram` and the existence of `chunk_trgm_new` agree after the first unit. |

### R4-F9 Boolean parsing of the option rows is lenient

| Field | Content |
|---|---|
| ID | R4-F9 |
| Class | note |
| Status | confirmed (probe) |
| Requirement | STO-097 (`keyword_options` records booleans); RR-3 (a row that cannot be read counts as differing) |
| Where | `src/retrellysrag/storage/keyword.py:152-154`, `:171-175` |
| Scenario | `{"split_identifiers": "false", "trigram": "false"}` parses as `KeywordOptions(True, True)`, because `bool("false")` is true. Live writes then try `chunk_trgm`, which does not exist. |
| Evidence | Probe: `string 'false' parsed as: KeywordOptions(split_identifiers=True, trigram=True)`. Only the migration (JSON booleans) and Task 21 write these rows, so a wrong value means a bug elsewhere. |
| Suggested fix | Require `isinstance(v, bool)` and treat any other value as malformed (`None` for `recorded_options`; R4-F4's class for `rebuild_state`). |

### R4-F10 The Review Focus 1 test does not pin the `chunk_fts` side of the trigram plan

| Field | Content |
|---|---|
| ID | R4-F10 |
| Class | note |
| Status | confirmed (probe) |
| Requirement | STO-094 / SR-5 (the `chunk_fts` filter); plan Review Focus 1 |
| Where | `tests/storage/test_keyword.py:409-415` |
| Scenario | The test asserts that `t` uses `INDEX <n>:L0`, but not that `f` is a rowid lookup. A plan that scanned `chunk_fts` for each trigram candidate would pass, and would be quadratic on a 1M-chunk corpus. |
| Evidence | Probe plans for `abc%`, `%abc`, `a%bcd`, `_abc`, `abc`, `SONDecodeErr`, `a_bcdef` and `é√x` are all `SCAN t ... INDEX 64:L0`, `SEARCH c USING INTEGER PRIMARY KEY`, `SCAN f VIRTUAL TABLE INDEX 0:=`. They are correct today on this system. |
| Suggested fix | Also assert that the `f` line ends in `INDEX 0:=` (or `INDEX \d+:=`) and that `c` is a primary-key search. |

### R4-F11 `2fast` gives nothing; the plan's sentence reads the other way

| Field | Content |
|---|---|
| ID | R4-F11 |
| Class | note |
| Status | confirmed (reading) |
| Requirement | STO-092 ("drop an identifier whose only piece is itself"); plan Task 16 test list ("`2fast` yields `fast` only from the match `fast`"); report deviation 4 |
| Where | `src/retrellysrag/storage/keyword.py:206-207`; `tests/storage/test_keyword.py:295` |
| Scenario | Body `2fast` is one `unicode61` token, `2fast`. The identifier match is `fast`, whose only piece is itself, so `ident` stays empty. A query for `fast` therefore misses the chunk. |
| Evidence | The literal spec text supports the implementation: the spec wins over the plan. The plan's wording is ambiguous. |
| Suggested fix | The coordinator confirms the reading. If `fast` should be findable, that is a spec change to STO-092 (for example, "an identifier preceded by a digit is kept"), not a code fix. |

## The report's deviations, judged

| # | Deviation | Verdict |
|---|---|---|
| 1 | `JOIN chunk_fts` added to the trigram statement | Sound. STO-094 and the plan's own SR-5 sentence require it. The plan stays on the index (R4-F10 probe). The mutation is caught by the STO-094 test. |
| 2 | `INDEX 64:L0`, not `INDEX 0:L0` | Sound. `ORDER BY t.rowid` sets FTS5's order flag, and the regex still rejects a full scan (`INDEX n:` with no `L0`). |
| 3 | `ident` split per column (joined by newlines) | Sound and matches STO-092's "in `heading`, `header`, `prefix` and `body`", but untested (R4-F2). |
| 4 | "Only piece is itself" compared in lowercase; `2fast` gives nothing | Sound against STO-092 (lowercase comes first in its sequence). See R4-F11. |
| 5 | The remove side of the dual writes covers every id | Sound. A gap id cannot have a new-table row: a unit writes its range and raises `covered_upto` in one transaction, and the first unit recreates the tables. The `lexical` gate on the add side is harmless: `index.lexical` is a per-corpus switch whose write discards the rebuild (COR-062, STO-283), so a live add with the row's `lexical` false does not arise. |
| 6 | A missing `chunks` row with trigram on raises `RuntimeError` | Correct behaviour (probe), untested (R4-F6). |
| 7 | Malformed `keyword_rebuild` raises; malformed `keyword_options` gives `None` | The `None` half is sound (RR-3). The raise half needs a class and a recovery path (R4-F4). |
| 8 | `trigram_search` reads through `ReadTxn._conn` | Acceptable. `ReadTxn` is a thin wrapper (`corpus.py:299-312`), the statement only reads, and the access stays inside `storage`. A public `ReadTxn.iterate` later would remove it. |
| 9 | The Review Focus test is also marked `probe` | Sound. CI's main step runs `-m "not manual"`, which includes it, and the probe step prints it. |
| 10 | `search` ignores `as_of` | Agreed in the R1-F7 audit (P4). |
| 11 | No `rebuild` method | Agreed in R1-F7 (Task 21). |
| 12 | The notice carries no `corpus` | Acceptable: the index does not know the corpus id, and P4's keyword leg attaches it. |
| 13 | The contract's source ids are labels | Sound: the binding stores them as `sources.source_id`. |

## Checked and found sound

- **STO-090:** the DDL in the M1 migration, `FTS_DDL` and `chunk_fts_new` (same `sqlite_master` SQL apart from the name); snake_case stays one token; phrases work.
- **STO-091 and TIR-050:** the five weights are per column in the order heading, header, prefix, body, ident; the score is `-bm25`, best first, ties broken by rowid; the bind order of the weights, the expression, the filter parameters and `LIMIT` is right.
- **STO-093:** replace is a delete then an insert, in the caller's transaction; existence is read from the contentless table only; no trigram `delete` is issued for an id with no row; the docsize sets agree after add, re-add and remove; a rollback keeps the row.
- **STO-094 (behaviour):**
  - The refusal runs before any statement, and the regex `[^%_]{3}` matches the trigram index's 3-character need.
  - The bound pattern has no `ESCAPE`.
  - The Python containment filter is literal for `%` and `_` and folds ASCII case only.
  - Reading stops at `limit` rows that pass.
  - Chunks only: no trigram row for an artifact.
  - `chunk_seq` is `AUTOINCREMENT` (`0001_base.sql:181`) and `upsert_chunk` refuses a changed text (`storage/chunks.py:153-165`), so "the chunk's current text" is the indexed text.
- **STO-095:** the filters sit inside the statement before `LIMIT`; `searchable_only` requires a placement in a `current`, `searchable = 1` version; `source_ids` goes through `json_each`; `filters=None` applies none; the `ValueError` message carries no query text (`from None`).
- **STO-096 and STO-108:** artifact ids at or above `2**62`; `dual_write` bounds (3, 4, 11, `2**62+3` true; 5, 10, `2**62+2` false), including chunk ids once `covered_upto` is in the artifact range.
- **STO-097:** rows follow the recorded options, never the configured values; a missing row means `NEW_CORPUS_OPTIONS`.
- **STO-151:** `chunk_fts` and `chunk_trgm` are in `VISIBLE_TABLES`; the guard regex captures `chunk_fts_new` whole, so rebuild-table writes commit without a raise; the FTS5 `INSERT INTO chunk_trgm (chunk_trgm, ...)` delete counts as a visible write.
- **STO-255:** `available` and `search` read in the same snapshot, give `[]`, and append exactly one catalogue notice (the message matches spec 02's catalogue row).
- **STO-283 dual writes:**
  - The row is read inside the caller's `BEGIN IMMEDIATE`, so acceptances by other processes (STO-053, STO-169) see the current `covered_upto`.
  - `ident` and trigram follow the row's options.
  - Removes delete from both tables with the old-text rule.
  - Writes with `table="rebuild"` without a row raise `RuntimeError`.
  - `create_rebuild_tables` drops and recreates both tables, and drops a leftover `chunk_trgm_new` when trigram is off.
- **STO-320 and MST-041:** `KeywordIndex` is moved to `PROTOCOLS`, with a lazy export and the default bound to the contract; no third-party type crosses the protocol; storage stays cheap to import.
- **Test names and platforms:** every test names its requirement ID; no platform skip; the plan has been checked on this system for wildcard positions and non-ASCII input. Windows and Linux rest on CI, as the report says.

## Audit (coordinator, 2026-12-01)

| Finding | Outcome |
|---|---|
| R4-F1 | Confirmed. Fix now in fix batch FB-4: `ValueError` with no query text for every malformed expression |
| R4-F2 | Confirmed (mutations survive). Fix now in FB-4: tests for STO-092's per-column `ident` rule |
| R4-F3 | Confirmed. Fix now in FB-4: tests for the artifact filter's role and searchable checks |
| R4-F4 | Class decided: a malformed `keyword_rebuild` row is treated like a missing one (dual writes skipped with a warning; `rebuild_state` returns None), so Task 21's unit starts over as its error boundary states for a missing row. Halting every document commit for a damaged progress row of derived data is out of proportion; the rebuild re-reads every chunk. Fix now in FB-4 |
| R4-F5 | Agreed. Fix now in FB-4: the contract suite covers the notice, the refusal and `ValueError`, and its type check sees a non-empty result |
| R4-F6 | Confirmed (behaviour right, untested). Fix now in FB-4 with FTS5's `integrity-check` |
| R4-F7 | Note. End-of-phase spec clarification (spec 02 open point 18): what `trigram_search` returns while a rebuild is pending, before P4 gives it a caller |
| R4-F8 | Told to Task 21 at dispatch: `create_rebuild_tables` and the rebuild row take their trigram setting from one value |
| R4-F9 | Confirmed. Fix now in FB-4: strict parsing |
| R4-F10 | Agreed. Fix now in FB-4 |
| R4-F11 | The spec's reading (STO-092) is accepted; the plan sentence is loose wording, no change |
