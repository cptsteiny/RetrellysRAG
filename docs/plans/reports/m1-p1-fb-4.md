# M1 P1 fix batch FB-4: Keyword index (review R4 findings)

| | |
|---|---|
| Plan | `docs/plans/2026-11-29-m1-p1-storage-core.md`, Task 16 |
| Review | `docs/plans/reviews/m1-p1-r4-keyword-index.md` (R4-F1 to F6, F9, F10) |
| Committed | no (the coordinator commits) |
| Requirements now covered by new passing tests | STO-092 (per-column `ident`), STO-094 (delete order and text, refusal, contract), STO-095 (every malformed expression, artifact filter), STO-097 (strict option rows), STO-255 (contract), STO-283 (malformed progress row) |

## Files

| File | Change |
|---|---|
| `src/retrellysrag/storage/keyword.py` | `_is_expression_error` rule; `_boolean` strict parse for `keyword_options` and `keyword_rebuild.options`; `rebuild_state` returns `None` and logs one warning for a malformed row; `log = logging.getLogger("retrellysrag.storage.keyword")` |
| `tests/storage/test_keyword.py` | helpers `add_link`, `check_trigram_index`, `drop_chunks_except`, `plant_meta`; `seed_artifact(..., role=)`; new test functions for F1, F2, F3, F4, F6, F9 (parametrized), 4 existing tests extended |
| `tests/storage/contracts/keyword_index_contract.py` | new contract tests for the refusal, `trigram_search`, malformed expressions and the pending notice (parametrized); the type-check test now sees a non-empty `trigram_search` result; two fixtures with SQLite defaults (see deviation 1) |

`tests/storage/test_protocols.py` is not changed.

## The fixes

| Finding | Fix |
|---|---|
| R4-F1 | A malformed expression is a primary `SQLITE_ERROR` from the fixed statement, except a `no such ...` error other than `no such column` (a missing table, module or function stays a database error). The `ValueError` message is fixed (`from None`), so no query text. This covers `NEAR(a b, x)` ("expected integer"), a NOT chain deeper than 256 ("fts5 expression tree is too large"), "parser stack overflow", "no such column: x" |
| R4-F4 | `rebuild_state` catches a row that does not parse, logs one warning (`the corpus_meta row 'keyword_rebuild' is malformed and is treated as missing`, no row text) and returns `None`. Live `add` and `remove` skip the dual writes (one warning per call); `table="rebuild"` raises `RuntimeError` as for a missing row |
| R4-F9 | `_boolean` accepts a JSON boolean only. `recorded_options` returns `None` for anything else (RR-3); `rebuild_state` treats it as malformed |

Code changes for F2, F3, F5, F6, F10: none (the behaviour was right; the tests were missing).

## Error boundaries

| Boundary | Error | Class | Test |
|---|---|---|---|
| `search` | any malformed expression (`SQLITE_ERROR`, not `no such table/module/function`) | `ValueError`, fixed message | `test_every_malformed_expression_is_a_value_error_without_its_text__STO_095` (10 expressions), `test_expression_message_carries_no_query_text__STO_095`, contract test |
| `search` | `SQLITE_ERROR` `no such table` | database error (`OperationalError`), not `ValueError` | `test_a_missing_table_is_not_a_value_error__STO_095` |
| `search` | busy, locked, corrupt, I/O | passes through | existing STO-095 error-class test |
| `add`/`remove` (live), `rebuild_state` | malformed `keyword_rebuild` row | treated as missing: dual writes skipped, one warning, no raise | `test_malformed_rebuild_row_is_treated_as_missing__STO_283` (8 rows) |
| `add`/`remove` with `table="rebuild"` | missing or malformed `keyword_rebuild` row | `RuntimeError` (caller error) | same test and the existing STO-283 test |
| `recorded_options` | malformed `keyword_options` | `None` (counts as differing, RR-3) | `test_recorded_options_parse_strictly__STO_097` (6 values) |
| `remove` with trigram on | the chunk's `chunks` row is gone | `RuntimeError`, the transaction rolls back whole | `test_trigram_delete_runs_before_the_chunk_row_and_with_its_text__STO_094` |

## Red run (step 1)

New and changed tests against `HEAD` code, in a scratch worktree (`git worktree add --detach`, the two test files copied in, run with `PYTHONPATH` set to the worktree; removed afterwards): `16 failed, 137 passed`.

| Failing test | Cause on old code |
|---|---|
| `test_every_malformed_expression_is_a_value_error_without_its_text__STO_095[NEAR(a b, x)]` and `[a NOT a NOT a ]` | `sqlite3.OperationalError: expected integer, got "x"` and `fts5 expression tree is too large` escape |
| `test_expression_message_carries_no_query_text__STO_095` | same `OperationalError` for `NEAR(a b, zqmarkerx)` |
| `test_recorded_options_parse_strictly__STO_097[value0..2]` | `"false"`, `1`/`0` and `None` parse as a `KeywordOptions` instead of `None` |
| `test_malformed_rebuild_row_is_treated_as_missing__STO_283` (8 rows) | `RuntimeError: the corpus_meta row 'keyword_rebuild' is malformed` from `rebuild_state` |
| `TestKeywordIndexDefault::test_contract_malformed_expression_is_a_value_error__STO_095[NEAR(a b, x)]` and `[a NOT a NOT a ]` | the same `OperationalError` through the contract |

The other new tests pass on the old code, because the code was right and the tests were missing. Each was shown to fail against a mutation (applied to the fixed `keyword.py` in the same scratch worktree, one at a time; the file was restored after each). Whole of `test_keyword.py` and `test_protocols.py` ran for each:

| Mutation | Failed tests (new ones in bold) |
|---|---|
| M1 `ident` from `fields.body` only (R4-F2) | **`test_ident_is_built_from_the_four_columns_each_split_alone__STO_092`** |
| M2 `split_identifiers("".join(columns))` (R4-F2) | **same test** |
| M3 artifact branch without `l.role = 'support'` (R4-F3) | **`test_artifact_filter_needs_support_to_a_passing_chunk__STO_095__STO_108`** |
| M4 artifact branch without `v.searchable = 1` (R4-F3) | **same test** |
| M5 trigram `delete` given the text plus `~` (R4-F6) | **`test_trigram_delete_runs_before_the_chunk_row_and_with_its_text__STO_094`**, `test_rows_follow_add_and_remove__STO_093`, `test_trigram_table_written_and_searched__STO_094`, both STO-283 tests (the last four through the new `integrity-check` calls) |
| M6 trigram `delete` skipped | the same five tests |
| M7 `_chunk_text` returns `''` for a missing chunk row (a remove after the chunk row is gone) | **the delete-order test** |
| M8 `chunk_fts` joined as `f.rowid + 0 = t.rowid` (R4-F10) | `test_fts5_contentless_delete_rename_and_trigram_like__STO_093__STO_094` (the plan line no longer ends in `INDEX n:=`) |
| M9 `available` always true (R4-F5) | `test_unavailable_while_migration_rebuild_pending__STO_255`, **contract `test_contract_pending_rebuild_gives_no_rows_and_a_notice__STO_255`** |
| M10 trigram refusal removed (R4-F5) | `test_trigram_table_written_and_searched__STO_094`, **contract `test_contract_trigram_refuses_short_substrings__STO_094` (5 cases)** |
| M11 expression errors not mapped to `ValueError` | the expression tests, including **contract `test_contract_malformed_expression_is_a_value_error__STO_095` (6 cases)** |

`integrity-check` with `rank = 1` compares the external-content index with every `chunks` row, so it fails for a chunk that is not indexed. It runs only where every chunk is indexed, or after the caller deleted the unindexed ones (`drop_chunks_except`).

## Commands and results

| Command | Result |
|---|---|
| `timeout 900 uv run pytest tests/storage/test_keyword.py tests/storage/test_protocols.py -q -p no:cacheprovider` (3.13) | exit 0: 161 passed (111 before this batch) |
| `timeout 900 uv run --isolated --python 3.12 pytest tests/storage/test_keyword.py tests/storage/test_protocols.py -q -p no:cacheprovider` | exit 0: 161 passed |
| `uv run pytest -m probe -s -q tests/storage/test_keyword.py` | 1 passed; plans printed, `f` is `SCAN f VIRTUAL TABLE INDEX 0:=`, `c` is `SEARCH c USING INTEGER PRIMARY KEY (rowid=?)` |
| `uv run ruff check` and `uv run ruff format` on the three files | all checks passed; unchanged after formatting |

Only the two test files above were run (other agents work in the tree); the coordinator runs the whole suite. Windows and Linux rest on CI: the new `integrity-check` calls and the 2,000-term and 5,000-parenthesis expressions have run on macOS only.

## Deviations and assumptions

1. **`tests/storage/test_protocols.py` is not touched, as the dispatch said, so the two new contract fixtures have SQLite defaults inside the contract class.** The contract needs `mark_rebuilding` (plant `keyword_rebuild_pending`) and `enable_trigram` to test the STO-255 notice and a non-empty `trigram_search`. They are defined in `KeywordIndexContract` and use the default binding's `_store` fixture and two helpers from `tests/storage/test_keyword.py`. A second backend overrides both. The cleaner place is the binding class `TestKeywordIndexDefault` in `test_protocols.py` (about 10 lines); an earlier attempt to edit that file was refused by the permission layer, as outside the files named. The coordinator may move them.
2. **The expression-error rule is by error code, not by a list of message prefixes** (the review's second suggestion). It reads: primary `SQLITE_ERROR`, and the message is not a `no such ...` other than `no such column`. The statement is fixed, so the expression is the only input that can produce such an error. A future SQLite message for a bad expression is covered; a bug in the statement itself that raises `SQLITE_ERROR` would now read as `ValueError` (the fixed message), which the first run of any `search` test would show.
3. **One warning per `add` call and per `remove` call**, not per id: the warning comes from `rebuild_state`, which each call reads once. The dispatch said "one warning" per live `add` and `remove`.
4. **Only the booleans are strict.** The integer fields of `keyword_rebuild` still go through `int(...)`, so `"5"` parses. The dispatch named the option rows only. A malformed `chunk_seq_bound` that does not convert (for example `"SECRETMARKER"`) is tested as malformed.
5. **R4-F7, R4-F8, R4-F11:** not part of this batch (audit outcomes in the review file).
6. **Note for Task 21:** a malformed `keyword_rebuild` row now reads as no row, so its first unit starts over (creates the tables, writes a fresh row). `rebuild_state` also warns on every call while the row stays malformed; the unit's write replaces the row.

## Not done

- No whole-suite run; no Windows or Linux run (CI).
