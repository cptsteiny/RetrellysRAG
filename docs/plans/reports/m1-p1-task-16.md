# M1 P1 Task 16: Keyword index

| | |
|---|---|
| Plan | `docs/plans/2026-11-29-m1-p1-storage-core.md`, Task 16 |
| Implementer | `implementer` sub-agent, 2026-11-30 to 2026-12-01 (one usage-limit stop; resumed from the files on disk) |
| Requirements now covered by passing tests | STO-090, STO-091, STO-092, STO-093, STO-094, STO-095, STO-096, STO-097, STO-108 (index ids of artifacts in the keyword index), STO-151 (the caller's raise for keyword writes), STO-255 (M1 part: lexical search unavailable with `STO_KEYWORD_REBUILDING`), STO-283 (the dual writes inside `add` and `remove`, the `rebuild` table writes, `create_rebuild_tables`, `rebuild_state`), STO-320 (M1 part: `KeywordIndex`, its default and contract suite) |
| Committed | no (the coordinator commits) |

## Files

| File | Change |
|---|---|
| `src/retrellysrag/storage/keyword.py` | new: `SqliteKeywordIndex`, `split_identifiers`, `KeywordOptions`, `recorded_options`, `RebuildOptions`, `KeywordRebuild` (with `dual_write`), `rebuild_state`, `create_rebuild_tables`, `ARTIFACT_INDEX_BASE`, `REBUILD_STATE_KEY`, `NEW_CORPUS_OPTIONS`, `FTS_DDL`, `TRGM_DDL`, `TRIGRAM_SEARCH_SQL` |
| `src/retrellysrag/storage/__init__.py` | `KeywordIndex` moved from `INDEX_NAMES` to `PROTOCOLS`; `SqliteKeywordIndex` exported (lazy table, `_load`, `__all__`, `TYPE_CHECKING` import) |
| `tests/storage/test_keyword.py` | new: 14 test functions (26 test items with the STO-092 parameter table) |
| `tests/storage/contracts/keyword_index_contract.py` | new: `KeywordIndexContract`, 7 tests |
| `tests/storage/test_protocols.py` | `KeywordIndex` in `PROTOCOL_NAMES`; `TestKeywordIndexDefault(KeywordIndexContract)` binding; the default in the defaults map; the Task 5 assertion "no default yet" now says KeywordIndex has one and VectorIndex not yet; the annotation loop de-duplicates the protocol names; `keyword` added to the cheap-import list |
| `src/retrellysrag/storage/codes.py` | not changed: `STO_KEYWORD_REBUILDING` was already there (05abb93), as the dispatch said |

## Red run (step 2)

1. Before any code, `uv run pytest tests/storage/test_keyword.py tests/storage/test_protocols.py -q`, exit 2:

   ```
   tests/storage/test_keyword.py:25: in <module>
       from retrellysrag.storage.keyword import (
   E   ModuleNotFoundError: No module named 'retrellysrag.storage.keyword'
   tests/storage/test_protocols.py:26: in <module>
       from retrellysrag.storage.keyword import SqliteKeywordIndex
   E   ModuleNotFoundError: No module named 'retrellysrag.storage.keyword'
   ERROR tests/storage/test_keyword.py
   ERROR tests/storage/test_protocols.py
   2 errors in 0.07s
   ```

2. Against a stub module with the names and no behaviour (every write a no-op, every read
   empty), the same command, exit 1, `31 failed, 68 passed`. Every Task 16 test failed, among
   them (assertion quoted):

   | Test | Failure |
   |---|---|
   | `test_snake_case_is_one_token_and_phrases_work__STO_090` | `assert [] == [1]` |
   | `test_identifier_splitting__STO_092[HTTPServer-http server]` (and 8 more cases; the 5 cases whose answer is empty passed against the stub) | `assert '' == 'http server'` |
   | `test_rows_follow_add_and_remove__STO_093` | `assert [] == [1]` |
   | `test_fts5_contentless_delete_rename_and_trigram_like__STO_093__STO_094` | its first assertion made through `SqliteKeywordIndex`: `assert set() == {1}` (the direct-SQL statements after it are the platform check) |
   | `test_keyword_writes_need_the_callers_epoch_raise__STO_093__STO_151` | `Failed: DID NOT RAISE RuntimeError` |
   | `test_search_returns_ids_and_scores_with_sql_filters__STO_095` | `assert set() == {1, 2, 3, 4, 5, 6, ...}` |
   | `test_dual_writes_inside_add_and_remove__STO_283`, `test_rebuild_table_writes_follow_the_rebuild_row__STO_283` | `sqlite3.OperationalError: no such table: chunk_fts_new` |
   | `test_sqlite_error_other_than_a_bad_expression_is_not_a_value_error__STO_095` | `Failed: DID NOT RAISE OperationalError` |
   | the seven `TestKeywordIndexDefault::test_contract_*` | e.g. `assert [] == [1]` |
   | `test_index_protocols_exported_and_runtime_checkable__STO_320` | `KeywordIndex` not yet in `storage.PROTOCOLS` |

3. The M0 test `test_protocols_live_in_storage_with_contract_suites__STO_320` on `HEAD` with
   `KeywordIndex` added to `PROTOCOL_NAMES` and no contract module (scratch worktree from
   `git worktree add --detach <scratch> HEAD`, removed afterwards):

   ```
   E           AssertionError: no contract suite for KeywordIndex
   1 failed in 0.16s
   ```

## What was built

- **Rows** (STO-093): `add` writes one `chunk_fts` row with `rowid = index_id`, replacing an
  existing one (delete, insert) in the caller's transaction. `remove` deletes; an id without a
  row changes nothing. Existence is read from the contentless table only (`SELECT rowid FROM
  chunk_fts WHERE rowid = ?`, or `chunk_fts_new`).
- **`ident`** (STO-091, STO-092, STO-097): filled from the **recorded** `split_identifiers`,
  else empty; a missing `keyword_options` row means `NEW_CORPUS_OPTIONS` (true, false). The
  configured `data.keyword.*` keys are never read.
- **`chunk_trgm`** (STO-094, choice 1): written for chunk ids only, when the recorded options
  say trigram, from the chunk's `chunks.text`. Deleted with FTS5's `delete` command passing the
  chunk's current text, only for an id the contentless table holds. A write or delete that
  needs the text of a chunk with no `chunks` row raises `RuntimeError` (a caller error:
  `remove` must run before the chunk row goes).
- **`search`** (STO-095, STO-255): `-bm25(chunk_fts, w1..w5)`, best first (ties by rowid),
  filters joined in the statement before `LIMIT` (chunk rows through `chunks`,
  `chunk_placements` and `source_versions`; artifact rows through their `support` links to
  chunks that pass). `filters=None` applies none. While `keyword_rebuild_pending` exists:
  `[]` and one `STO_KEYWORD_REBUILDING` notice appended to `notices` when given. A malformed
  FTS5 expression raises `ValueError` with a fixed message (no query text in it).
- **`trigram_search`** (STO-094, SR-5): refusal before any statement; `[]` with trigram off;
  otherwise the statement below, read row by row, each row kept when its `chunks.text`
  contains the substring under ASCII-only case folding, stopping at `limit`.
- **Dual writes** (STO-283, SR-4): `add(table="live")` reads `rebuild_state`; with a row whose
  `options.lexical` is true and `dual_write(index_id)` true, the row also goes to
  `chunk_fts_new` (and `chunk_trgm_new` for a chunk when the row says trigram), with `ident`
  from the row's options. `remove(table="live")` deletes from the new tables too, for every
  id it is given. `table="rebuild"` writes only the new tables, with the row's options;
  without a row it raises `RuntimeError`. None of these raise the epoch.
- **`create_rebuild_tables`**: drops both new tables, creates `chunk_fts_new` from `FTS_DDL`
  (the migration's text with the name open) and, when trigram, `chunk_trgm_new` from
  `TRGM_DDL`.

### The trigram statement and its plan

```sql
SELECT t.rowid, c.text FROM chunk_trgm AS t
 JOIN chunks AS c ON c.chunk_seq = t.rowid
 JOIN chunk_fts AS f ON f.rowid = t.rowid
 WHERE t.text LIKE '%' || ? || '%' ORDER BY t.rowid
```

Plan printed by the Review Focus test (SQLite 3.53.1, macOS, Python 3.13), the same for
`SONDecodeErr` and `json_decode`:

```
SCAN t VIRTUAL TABLE INDEX 64:L0
SEARCH c USING INTEGER PRIMARY KEY (rowid=?)
SCAN f VIRTUAL TABLE INDEX 0:=
plan with ESCAPE (not used): SCAN t VIRTUAL TABLE INDEX 64: ...
```

`L0` is the trigram index answering the `LIKE`; `64` is FTS5's flag for "ordered by rowid"
(the plan's probe had no `ORDER BY` and printed `INDEX 0:L0`). The test asserts `INDEX
<n>:L0`. The `ESCAPE` form loses the `L0` constraint (a full scan), as choice 1 says. The test
is marked `probe` as well, so CI's step `uv run pytest -m probe -s -q` prints
`sqlite_version()` and both plans on each system; it also runs in the ordinary test step.

## Error boundaries

| Boundary | Error | Class | Test |
|---|---|---|---|
| `trigram_search` | no run of 3 characters free of `%` and `_` | `ValueError` (programming error), before any statement | `test_trigram_table_written_and_searched__STO_094` (statement spy records none) |
| `search` | malformed FTS5 expression (`SQLITE_ERROR` with an FTS5 message) | `ValueError` | `test_search_returns_ids_and_scores_with_sql_filters__STO_095` |
| `search` | any other `sqlite3.OperationalError` (busy, locked, I/O) | passes through with its own class, never `ValueError` | `test_sqlite_error_other_than_a_bad_expression_is_not_a_value_error__STO_095` |
| `add`/`remove` with `table="rebuild"` | no `keyword_rebuild` row | `RuntimeError` (caller error) | `test_rebuild_table_writes_follow_the_rebuild_row__STO_283` |
| `add`/`remove` with trigram on | the chunk has no `chunks` row | `RuntimeError` (caller error; the text cannot be guessed) | not tested (see deviation 6) |
| a write without the caller's epoch raise | the store's guard | `RuntimeError`, rolled back | `test_keyword_writes_need_the_callers_epoch_raise__STO_093__STO_151` |

## Commands and results

| Command | Result |
|---|---|
| `timeout 600 uv run pytest tests/storage/test_keyword.py tests/storage/test_protocols.py -q` (3.13) | exit 0: 100 passed |
| `timeout 900 uv run pytest tests/storage -q -p no:cacheprovider` (3.13) | exit 0: 506 passed, 1 deselected (3 min 5 s) |
| `timeout 900 uv run --isolated --python 3.12 pytest tests/storage/test_keyword.py tests/storage/test_protocols.py tests/storage/test_m1_schema.py -q` | exit 0: 123 passed |
| `uv run pytest -m probe -s -q tests/storage/test_keyword.py` | 1 passed, plans printed as above |
| `uv run ruff check` and `uv run ruff format` on the five files | all checks passed; formatted |

Mutation checks (each applied to `keyword.py`, run, and reverted; the file is identical to the
tested version afterwards):

| Mutation | Tests that failed |
|---|---|
| `chunk_fts` join removed from the trigram statement | `test_trigram_table_written_and_searched__STO_094` |
| trigram `delete` issued without the existence check | `test_rows_follow_add_and_remove__STO_093`, `test_trigram_table_written_and_searched__STO_094`, both STO-283 tests |
| `ident` filled whatever the options say | `test_ident_column_filled_when_recorded_on__STO_091`, both STO-283 tests |
| Python containment filter removed | `test_trigram_table_written_and_searched__STO_094` |
| every `OperationalError` mapped to `ValueError` | `test_sqlite_error_other_than_a_bad_expression_is_not_a_value_error__STO_095` |

Other agents were working in the tree, so I ran `tests/storage` only, not the whole suite.

## Deviations and assumptions

1. **The trigram statement joins `chunk_fts`.** The plan gives the statement "exactly" without
   that join, and in the same item says "the statement joins `chunk_fts` on the rowid" (SR-5).
   STO-094: "It keeps only rows whose chunk has a `chunk_fts` row". I added `JOIN chunk_fts AS
   f ON f.rowid = t.rowid`; the plan still uses the trigram index (`L0`) and a rowid lookup on
   `chunk_fts`.
2. **Plan string `INDEX 64:L0`, not `INDEX 0:L0`.** The `ORDER BY t.rowid` the plan requires
   sets FTS5's ordering flag (64). The test checks `INDEX <n>:L0`.
3. **`ident` is split from the four columns joined by a newline**, not from
   `heading + header + prefix + body` concatenated. STO-092: "Match `[A-Za-z_][A-Za-z0-9_]*` in
   `heading`, `header`, `prefix` and `body`". Plain concatenation would join the last word of
   one column with the first of the next into one identifier.
4. **"Only piece is itself" compares lowercase.** STO-092: "drop an identifier whose only piece
   is itself". `Decoder` gives the single piece `decoder` and is dropped, since the
   case-folding tokenizer already indexes `decoder`. `2fast` gives nothing (the match is
   `fast`); `x2fast` gives `fast`. The plan line "`2fast` yields `fast` only from the match
   `fast`" read as: the match is `fast`, which the drop rule then removes.
5. **The remove side of the dual writes covers every id it is given**, not only ids where
   `dual_write` is true. Plan: "The remove side runs for every id whatever the options say, so
   no row outlives its entry". STO-283 says ids between `covered_upto` and the bounds "are left
   to the units". A unit writes its range and raises `covered_upto` in one transaction, so no
   new-table row can exist in that gap. Removing there changes nothing but makes the rule
   hold whatever the unit order. The add side is gated by `dual_write` **and** by the row's
   `options.lexical` (STO-283: "while it is false, units write no rows"; RR-7). The plan does
   not say the gate applies to dual writes; I applied it so the new tables match what the
   units build. Tested at the end of `test_dual_writes_inside_add_and_remove__STO_283`.
   `table="rebuild"` writes as told: the unit decides about `lexical`.
6. **A missing `chunks` row with trigram on raises `RuntimeError`.** The plan's order rule
   ("`remove` therefore runs before the caller deletes or changes `chunks.text`") would
   otherwise fail silently: the delete command needs the old text. This path has no test.
7. **`recorded_options` returns `None` for a malformed row as well as a missing one**, so a
   malformed row also counts as differing and Task 21 rebuilds. A malformed `keyword_rebuild`
   row makes `rebuild_state` raise `RuntimeError`, because ignoring it would stop dual writes
   in silence. Task 21 writes that row.
8. **`trigram_search` reads the cursor through `ReadTxn._conn`.** `ReadTxn.query` fetches every
   row, and the plan requires reading row by row with no `LIMIT`. `storage/corpus.py` is not
   Task 16's file, so I added no iterator method there; the access stays inside `storage`.
   Task 10 or later could add a public `ReadTxn` iterator.
9. **The Review Focus test is also marked `probe`**, so the CI probe step prints its
   output. It still runs in the ordinary test step and asserts there.
10. **`search` ignores `as_of`.** `KeywordFilters` has no `as_of` (R1-F7 audit: P4 applies it).
    STO-095 names it; P4 adds it.
11. **No `rebuild` method** on `KeywordIndex` (R1-F7, agreed deviation; Task 21's job).
12. **`STO_KEYWORD_REBUILDING`'s notice carries no `corpus`**: the index does not know the
    corpus id, so the caller (P4's keyword leg) can attach it.
13. **The contract's `seed` source ids are plain labels** (`src_a`, `src_b`). The default
    binding stores them as the `sources.source_id` (`seed_version(..., sid=...)`), so filters
    take the same strings.

## Not done

- No Windows or Linux run here: CI on three systems is the check for the FTS5 behaviours
  (Review Focus 1).
- Whole suite not run (parallel agents in the tree); the coordinator runs it before the commit.
