# M1 P1 fix batch FB-3: review R6 findings on Task 17 (embeddings in SQLite)

Plan: `docs/plans/2026-11-29-m1-p1-storage-core.md`, Task 17. Review:
`docs/plans/reviews/m1-p1-r6-embeddings.md` (R6-F1 to R6-F5). Not committed (per dispatch).

## Files

| File | Change |
|---|---|
| `src/retrellysrag/storage/protocols.py` | `VectorIndex.add` gains `*, rejected: list[int] \| None = None`; `VectorIndex.ensure_space` gains `*, created: list[str] \| None = None`; both documented |
| `src/retrellysrag/storage/embeddings.py` | `ensure_space(created=)`; `add` refuses a duplicate index id before any write and orphans the id's non-orphan row of the space when its vector is refused; `wanting` and `coverage` read `embeddings` through `INDEXED BY embeddings_live`; module docstring (errors, epoch) updated |
| `src/retrellysrag/storage/migrations/corpus/0002_m1.sql` | New partial index `embeddings_live ON embeddings (model_fingerprint, chunk_seq, truncated, orphaned_at) WHERE orphaned_at IS NULL` (amended in place, STO-251) |
| `tests/storage/contracts/vector_index_contract.py` | Four new contract tests, each run for `float16` and `float32` |
| `tests/storage/test_embeddings.py` | STO-105 test asserts covering-index plans; four new tests |
| `tests/storage/test_m1_schema.py` | `CORPUS_INDEXES["embeddings"]` lists the new partial index |

## Fixes and their tests

| Finding | Fix | Tests |
|---|---|---|
| R6-F1 | `rejected` on the protocol's `add` (keyword-only, default `None`, same as `SqliteVectorIndex.add`) | contract `test_contract_unstorable_vectors_rejected__STO_100` (NaN, inf, zero vector: no row, absent from `get_vectors` and `find_vector`, ids in `rejected` in batch order, still in `wanting`, not counted by `coverage`; without `rejected` still not stored); `test_protocol_add_and_ensure_space_keywords__STO_100__STO_101` (protocol and default: keyword-only, default `None`) |
| R6-F2 | Partial covering index `embeddings_live`; the correlated `EXISTS` of `wanting`/`coverage` and `coverage`'s live-row count name it with `INDEXED BY` | `test_coverage_and_wanting__STO_105` captures every statement `coverage` and `wanting` issue (trace callback), runs `EXPLAIN QUERY PLAN` on each, and asserts every `SEARCH`/`SCAN` of `embeddings` (alias `e` or the table) is `USING COVERING INDEX embeddings_live`; it also checks the chunk, artifact and count statements were all captured, so the check is not vacuous. `test_m1_corpus_tables_and_columns__STO_257` lists the index |
| R6-F3 | A refused vector orphans the id's non-orphan row of that space in the same call (`UPDATE ... SET orphaned_at`), only in that space | contract `test_contract_rejected_reembed_leaves_no_serving_row__STO_100`; `test_rejected_reembed_orphans_the_old_row__STO_100__STO_109` (old row orphaned with its old hash and id, the other space's row untouched, a refused id with no row gets none, `wanting` lists it, `coverage` drops it, `find_vector` finds the old hash only as an orphan, a second refusal keeps the first `orphaned_at`) |
| R6-F4 | Duplicate index id in one batch: `ValueError` naming the id, checked with the lengths before any write | contract `test_contract_duplicate_index_id_refused__STO_109`; `test_duplicate_index_id_in_a_batch_refused__STO_109` (no row written inside the transaction, `rejected` untouched, the other id's row unchanged) |
| R6-F5 | `ensure_space(..., *, created: list[str] \| None = None)`: the call that creates the space appends the fingerprint; a call that finds it or raises appends nothing | contract `test_contract_ensure_space_reports_creation__STO_101`; `test_caller_raises_space_exactly_when_created__STO_101__STO_151` (an embed batch that ensures the space and raises `space` if created, else `embeddings`: the first batch raises the epoch once with `space`, the second once with `embeddings`; an `ensure_space` of the existing space alone commits without a raise and appends nothing; a refused second fingerprint appends nothing) |

Requirements now covered by passing tests for these findings: STO-100, STO-101, STO-105,
STO-109, STO-151 (the `space` reason), STO-320 (contract suite, both dtypes), MST-040.

## Red run

Run against HEAD (`25cf47c`'s code; HEAD had moved to `444a103`, a docs-only commit) in a scratch
worktree (`git worktree add --detach <scratchpad>/fb3-head HEAD`), with the three new test files
copied in:

`timeout 600 uv run pytest tests/storage/test_embeddings.py tests/storage/test_protocols.py "tests/storage/test_m1_schema.py::test_m1_corpus_tables_and_columns__STO_257" -q -p no:cacheprovider` → exit 1, `12 failed, 94 passed`:

```
FAILED tests/storage/test_embeddings.py::test_coverage_and_wanting__STO_105
  E  assert 'USING COVERING INDEX embeddings_live ' in 'SEARCH e USING INDEX embeddings_space_chunk (model_fingerprint=? AND chunk_seq=?)'
FAILED tests/storage/test_embeddings.py::test_protocol_add_and_ensure_space_keywords__STO_100__STO_101
  E  KeyError: 'rejected'
FAILED tests/storage/test_embeddings.py::test_rejected_reembed_orphans_the_old_row__STO_100__STO_109
  E  assert None is not None            (the old row was not orphaned)
FAILED tests/storage/test_embeddings.py::test_duplicate_index_id_in_a_batch_refused__STO_109
  E  Failed: DID NOT RAISE ValueError
FAILED tests/storage/test_embeddings.py::test_caller_raises_space_exactly_when_created__STO_101__STO_151
  E  TypeError: SqliteVectorIndex.ensure_space() got an unexpected keyword argument 'created'
FAILED tests/storage/test_protocols.py::TestVectorIndexDefault::test_contract_rejected_reembed_leaves_no_serving_row__STO_100[float16]  (AssertionError)
FAILED tests/storage/test_protocols.py::TestVectorIndexDefault::test_contract_rejected_reembed_leaves_no_serving_row__STO_100[float32]  (AssertionError)
FAILED tests/storage/test_protocols.py::TestVectorIndexDefault::test_contract_duplicate_index_id_refused__STO_109[float16]  (DID NOT RAISE ValueError)
FAILED tests/storage/test_protocols.py::TestVectorIndexDefault::test_contract_duplicate_index_id_refused__STO_109[float32]  (DID NOT RAISE ValueError)
FAILED tests/storage/test_protocols.py::TestVectorIndexDefault::test_contract_ensure_space_reports_creation__STO_101[float16]  (TypeError ... 'created')
FAILED tests/storage/test_protocols.py::TestVectorIndexDefault::test_contract_ensure_space_reports_creation__STO_101[float32]  (TypeError ... 'created')
FAILED tests/storage/test_m1_schema.py::test_m1_corpus_tables_and_columns__STO_257
  E  AssertionError: embeddings ... Extra items in the right set: (('model_fingerprint', 'chunk_seq', 'truncated'), False, True)
```

The schema test's expected tuple was then widened to four columns (see deviation 2); HEAD has no
such index, so it fails on HEAD either way.

`test_contract_unstorable_vectors_rejected__STO_100` passes on HEAD, as expected: the committed
SQLite class already rejects. As asked, it was shown to fail against a **probe backend that
stores them**: a temporary file in the scratch worktree, `TestProbeStoresUnstorable`, a subclass
of the `TestVectorIndexDefault` binding with `embeddings._normalized` monkeypatched to
`v / np.linalg.norm(v)` cast to the dtype (never rejects):

```
FAILED ...TestProbeStoresUnstorable::test_contract_unstorable_vectors_rejected__STO_100[float16]
FAILED ...TestProbeStoresUnstorable::test_contract_unstorable_vectors_rejected__STO_100[float32]
  >       assert rejected == [nan, inf, zero]
  E       AssertionError
```

Re-run with the fixed code copied into the worktree: the probe binding fails exactly the two
rejection tests (`unstorable_vectors_rejected` and `rejected_reembed_leaves_no_serving_row`, both
dtypes; `4 failed`), and the real binding passes all its tests (`56 passed`). The probe file and
the worktree were then removed (`git worktree remove --force`).

## Commands and results (green)

| Command | Result |
|---|---|
| `timeout 600 uv run pytest tests/storage/test_embeddings.py tests/storage/test_protocols.py tests/storage/test_m1_schema.py -q -p no:cacheprovider` (3.13) | 129 passed, exit 0 |
| `timeout 900 uv run --isolated --python 3.12 pytest tests/storage/test_embeddings.py tests/storage/test_protocols.py tests/storage/test_m1_schema.py -q -p no:cacheprovider` | 129 passed, exit 0 |
| `timeout 900 uv run pytest tests/storage -q -p no:cacheprovider` (3.13; other agents' uncommitted work is in the tree) | 571 passed, 1 deselected in 349 s, exit 0 (started before a docstring-only reflow in `embeddings.py`; the three files above were re-checked by ruff after it) |
| `uv run ruff check` on the six files | All checks passed, exit 0 |
| `uv run ruff format` / `ruff format --check` on the six files | already formatted, exit 0 |

The whole suite was not run: Task 8, FB-2 and a reviewer work in the same tree.

## Deviations and assumptions

1. **R6-F5: a keyword-with-default out-list, not a new read method.** `ensure_space(txn,
   fingerprint, dim, fingerprint_json, *, created: list[str] | None = None)` on the protocol and
   the default; the creating call appends the fingerprint. Chosen because it is the smallest
   change that keeps the plan's Interfaces intact: positional signature and return type
   unchanged, and it mirrors `add`'s `rejected`. A new `space()` read method would have changed
   the protocol's method set, which `test_index_protocols_exported_and_runtime_checkable__STO_320`
   in `tests/storage/test_protocols.py` (outside this batch's files) pins to
   `VECTOR_INDEX_M1_METHODS`. Spec text read: STO-151 "a space created (STO-101, `build_beside`)
   ... `space`" and "A transaction that makes several of these changes raises the epoch once,
   with the reason of the first"; plan Task 17 "`space` for the `ensure_space` that creates the
   first space". The caller-pattern test raises `space` when `created` is non-empty, else
   `embeddings`. P3's embed job plan should use this.
2. **R6-F2: the index has four columns and the queries pin it.** The suggested
   `(model_fingerprint, chunk_seq, truncated) WHERE orphaned_at IS NULL` was not covering on
   SQLite 3.53.1: the query names `orphaned_at`, and SQLite counts a partial index as covering
   only when it holds every column the query names (observed: `SEARCH e USING INDEX
   embeddings_live`, not `COVERING`). `orphaned_at` (always null in this index) is therefore a
   fourth column. Even then the planner chose the unique `embeddings_space_chunk` for the
   correlated `EXISTS` (equality on all columns of a unique index), so the two `EXISTS` and the
   live-row count name the index with `INDEXED BY embeddings_live`. That pins the plan across
   SQLite versions on the three CI systems; if the index were ever missing the statement fails
   loudly ("no such index") rather than silently reading rows. Spec text read: STO-105 "found by
   index with no read of `vector`"; STO-251 "Before the first public release a script may be
   amended in place".
3. **Spec 02 section 5 lists the `embeddings` indexes** (catalogue row: "unique
   (`model_fingerprint`, `chunk_seq`); (`model_fingerprint`, `index_text_sha256`); `orphaned_at`
   where not null"). The new `embeddings_live` index is not in that row. Specs are outside this
   batch's files: **the coordinator should add it to spec 02's catalogue row** (and, if wanted,
   the plan's Task 4 index list).
4. **R6-F3: the reading chosen is "orphan the old row".** Per the dispatch, STO-100's "the chunk
   gets no row" holds for a refused re-embed: the id's non-orphan row in **that space only** is
   orphaned in the same call (not deleted), so it stays reusable by its own hash (STO-102) for
   the grace period and is collected later (STO-103). Other spaces are untouched, since the
   refusal is about this model's vector. This narrows TIR-063's "stays findable" (STO-109): a
   chunk whose new embedding is refused is not dense-findable until it is embedded again; it is
   listed by `wanting`, so the embed job retries it. The contract test allows a backend to
   delete instead of orphan (`old is None or old.orphaned`). Error class: none; the caller's
   epoch raise (`embeddings`) covers the orphaning, which is a visible change in the same
   transaction.
5. **R6-F4: `ValueError` before any write**, naming the id, checked in the same pass as the
   lengths; it is an input error the caller's transaction rolls back on, never retried.

## Error classes at this boundary

Unchanged in kind: `ValueError` (wrong length, duplicate index id, unknown space, `dim`
mismatch, missing copy source) and `RuntimeError` (a second active space) are programming or
input errors; the caller's transaction rolls back; none is retried. A refused vector is not an
error: reported in `rejected` (the embed job fails that item, STO-167). This part catches no
errors.

## Not done

Nothing in the batch's scope. Spec 02's catalogue row needs the new index (deviation 3).
