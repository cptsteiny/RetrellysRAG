# M1 P1 fix batch FB-7 (FB2-F1, FB4-F1)

## Files changed
- `src/retrellysrag/storage/settings.py`: `CorpusSettings.unset(txn, key, *, effective=None)`; new `_check_unset`.
- `src/retrellysrag/storage/keyword.py`: `_is_expression_error` is now an allow-list.
- `tests/config/test_corpus_layer.py`: 3 tests (CFG-103, CFG-120, CFG-013). The `CorpusSettings` tests live here; there is no `tests/storage/test_settings*.py`.
- `tests/storage/test_keyword.py`: 1 probe test + 6 parametrized cases (STO-095).

## FB2-F1 (unset vs CFG-103)
`unset` removes a row only after the key's cross-key rules pass on the state after the removal; otherwise `RagError CFG_VALUE_INVALID` and nothing is written (no row change, no epoch). The value after the unset is the layer below: for a `ConfigSnapshot` its user layer or default (`snapshot.with_corpus(EMPTY).get(key)`), for any other view or none the registry default. It goes through `KeyRegistry.validate(key, lower, "corpus", view=effective)`, the same check `set` uses.
Skipped (allowed): no row (returns False as before), unknown key or a key with no rules, and a row whose removal changes no effective value (already ignored by the load, or equal to the layer below), so a broken pair can still be cleaned up.

Red run (before the code), `uv run pytest tests/config/test_corpus_layer.py -k unset`:
```
FAILED test_unset_that_would_break_a_pair_is_refused__CFG_103__CFG_120
FAILED test_unset_falls_back_to_the_user_layer_value__CFG_103__CFG_013
FAILED test_unset_of_an_unchanged_effective_value_is_allowed__CFG_103__CFG_013
E  TypeError: CorpusSettings.unset() got an unexpected keyword argument 'effective'   (x3)
```
The red is the missing keyword, so it shows the API gap only; the reviewer's probe (unset returned True and left `low = 60`) is the evidence of the behaviour. After the change the refusal is asserted (code `CFG_VALUE_INVALID`, rows and epoch unchanged).

## FB4-F1 (SQLITE_ERROR rule)
`_is_expression_error`: primary code `SQLITE_ERROR` and a message starting with one of `fts5: `, `unterminated string`, `no such column`, `unknown special query`, `expected integer`, `fts5 expression tree is too large` (the messages probed on SQLite 3.53.1 for every expression in `MALFORMED_EXPRESSIONS`, all of which still pass). Anything else is re-raised as it came (`sqlite3.OperationalError`), which is how the module already treats a missing table and a locked database; busy, corrupt and I/O codes keep their class through the store's transaction (`translate`, STO-288). I did not map "invalid fts5 file format" to `STO_DB_CORRUPT`: STO-288 names only `SQLITE_CORRUPT` and `SQLITE_NOTADB`, and this error has code 1.

Red run, `uv run pytest tests/storage/test_keyword.py -k "damaged_fts5 or only_parser"`: 5 failed, 2 passed:
```
FAILED test_a_damaged_fts5_format_row_is_a_database_error_not_a_value_error__STO_095
FAILED test_only_parser_messages_..._[invalid fts5 file format (found 99, expected 4 or 5) - run 'rebuild']
FAILED ..._[unable to use function MATCH in the requested context]
FAILED ..._[SQL logic error]
FAILED ..._[something SQLite says in a later release]
E  ValueError: the keyword expression is malformed
```
(`no such table` and `no such module` passed already, as intended.) The probe test sets `chunk_fts_config.v = 99` for `k = 'version'` on a closed corpus, reopens a store and searches; it expects `sqlite3.OperationalError` containing "invalid fts5 file format". The parametrized test was renamed afterwards to `test_sqlite_error_messages_outside_the_parser_allow_list_are_database_errors__STO_095`.

## Green runs (all exit 0)
- `uv run pytest tests/config/test_corpus_layer.py tests/storage/test_keyword.py`: 87 passed (Python 3.13)
- `uv run --isolated --python 3.12 pytest` on the same files: 87 passed
- `uv run ruff check` on the 2 source and 2 test files: All checks passed
- `uv run ruff format --check` on the same: 4 files already formatted

## Deviations and assumptions
1. Without `effective`, `unset` checks against the registry defaults only, which hold no corpus rows, so it cannot see a stored paired row. This matches `set` ("defaults stand in", `check_corpus_write`). The reviewer's scenario is refused when a snapshot is passed (tested). I removed my first assertion that the no-view call refuses, since it cannot hold.
2. For a view that is not a `ConfigSnapshot`, the layer below is the registry default (such a view does not expose it); a caller with a user layer must pass a snapshot.
3. The "unchanged effective value" skip is my addition (cleaning up a row the load already ignores must stay possible).
4. `"fts5: "` as a prefix also admits other `fts5: ` messages of the module (for example the `detail = none` column-filter message); all concern the expression.
5. Ran only the two test files above, not the whole suite (other agents are editing the tree).
