# M1 P1 Task 17: Embeddings in SQLite

Plan: `docs/plans/2026-11-29-m1-p1-storage-core.md`, Task 17. Not committed (per dispatch).

## Files

| File | Change |
|---|---|
| `src/retrellysrag/storage/embeddings.py` | New. `SqliteVectorIndex` (SQLite part), `INDEXABLE_ARTIFACT_KINDS` |
| `src/retrellysrag/storage/__init__.py` | `VectorIndex` moved from `INDEX_NAMES` into `PROTOCOLS`; `SqliteVectorIndex` exported (lazy `_load` branch `embeddings`) |
| `tests/storage/test_embeddings.py` | New. The ten tests of Step 1 |
| `tests/storage/contracts/vector_index_contract.py` | New. `VectorIndexContract`, SQLite part, six tests, parametrized over `db_dtype` `float16` and `float32` (R1-F3) |
| `tests/storage/test_protocols.py` | `VectorIndex` in `PROTOCOL_NAMES`; `TestVectorIndexDefault` binding; the default in the defaults map; `PENDING_METHODS` (see deviation 1); `embeddings` in the cheap-import list; the `PROTOCOLS` assertion now expects both index protocols |

## Requirements covered by passing tests

STO-100, STO-101, STO-102, STO-103, STO-104, STO-105, STO-106, STO-108, STO-109 (`test_embeddings.py`);
STO-100, STO-102, STO-103, STO-106, STO-109, STO-320 (contract suite, each for both dtypes); MST-040, MST-041, STO-320 (`test_protocols.py`).

## Red run (Step 2)

Run 1, tests only, no module:
`timeout 600 uv run pytest tests/storage/test_embeddings.py tests/storage/test_protocols.py -q -p no:cacheprovider`

```
E   ModuleNotFoundError: No module named 'retrellysrag.storage.embeddings'
ERROR tests/storage/test_embeddings.py
ERROR tests/storage/test_protocols.py
2 errors in 0.11s
```

Run 2, against a stub `embeddings.py` whose eight methods raise `NotImplementedError`
(`__init__.py` not yet changed): `23 failed, 70 passed`, exit 1. Failing:

```
FAILED tests/storage/test_embeddings.py::test_vectors_normalized_then_cast__STO_100
FAILED tests/storage/test_embeddings.py::test_space_rows_and_first_space_active__STO_101
  E   AssertionError: Regex pattern did not match.  Expected regex: 'epoch'  Actual message: ''
FAILED tests/storage/test_embeddings.py::test_find_and_copy_by_index_text_hash__STO_102
FAILED tests/storage/test_embeddings.py::test_orphaning_keeps_rows_for_reuse__STO_103
FAILED tests/storage/test_embeddings.py::test_embed_batch_is_one_fenced_transaction__STO_104
FAILED tests/storage/test_embeddings.py::test_coverage_and_wanting__STO_105
FAILED tests/storage/test_embeddings.py::test_get_vectors_returns_float32_and_omits_missing__STO_106
FAILED tests/storage/test_embeddings.py::test_artifact_index_ids__STO_108
FAILED tests/storage/test_embeddings.py::test_reindexed_chunk_replaces_its_orphan_row__STO_103__STO_109
FAILED tests/storage/test_embeddings.py::test_add_replaces_and_old_vector_serves_until_commit__STO_109
FAILED tests/storage/test_protocols.py::TestVectorIndexDefault::test_contract_*[float16] (6 tests)
FAILED tests/storage/test_protocols.py::TestVectorIndexDefault::test_contract_*[float32] (6 tests)
  E   NotImplementedError   (21 tests)
FAILED tests/storage/test_protocols.py::test_index_protocols_exported_and_runtime_checkable__STO_320
  E   AssertionError: VectorIndex
  E   assert 'VectorIndex' in ('Registry', 'CorpusStore', ...) = storage.PROTOCOLS
```

`test_storage_defaults_satisfy_protocols__MST_040` passed against the stub (it has the eight
SQLite methods, which is what that test now checks for `VectorIndex`); before the stub it failed
at import with the module error above.

One assertion was added after the green run, on the pre-scaling of assumption 2: a vector of
`1e-30` values is stored. Its premise was checked directly: in float32, `np.linalg.norm` of eight
`1e-30` values is `0.0`, and the norm of eight `1e20` values is `inf`, so normalizing without the
pre-scaling would reject both.

## Commands and results (green)

| Command | Result |
|---|---|
| `timeout 600 uv run pytest tests/storage/test_embeddings.py tests/storage/test_protocols.py -q -p no:cacheprovider` (3.13) | 93 passed, exit 0 |
| `timeout 600 uv run --isolated --python 3.12 pytest tests/storage/test_embeddings.py tests/storage/test_protocols.py -q -p no:cacheprovider` | 93 passed, exit 0 |
| `timeout 600 uv run pytest tests/storage -q -p no:cacheprovider` (3.13; other agents' uncommitted work is in the tree) | 14 failed (all Task 8 in-progress files), 530 passed; see below |
| `uv run ruff check` on the five files | All checks passed, exit 0 |
| `uv run ruff format` on the five files | 2 reformatted, then clean, exit 0 |

The whole suite was not run: other agents work in the tree (Tasks 6, 8, fix batch FB-1).

**Storage directory run** (3.13, 4 min 3 s): `14 failed, 530 passed, 1 deselected`, exit 1. All
14 failures are in Task 8's untracked, in-progress files `tests/storage/test_lease_os_lock_retry.py`
(10) and `tests/storage/test_lease_released_at.py` (4). They fail on lease code not written yet,
for example `AttributeError: 'WorkerLease' object has no attribute 'on_os_lock'` and
`module 'retrellysrag.storage.lease' has no attribute 'before_lock_release'`. Those files and
`storage/lease.py` are not Task 17's, so I reported this and fixed nothing. Every other storage
test passed, including the M0 and wave 2 suites that import `storage/__init__.py`.

## Deviations and assumptions

1. **The defaults test checks the SQLite methods of `VectorIndex` until Task 18.** The plan has
   Task 17 put `VectorIndex` in `PROTOCOL_NAMES` with "the default" in the defaults map, but
   Task 5 declared all fifteen M1 methods on the protocol, including Task 18's seven file methods
   (`publish`, `tombstone`, `search_dense`, `rebuild`, `delete_space`, `tombstone_stale`,
   `sweep_leftovers`). `isinstance(SqliteVectorIndex(...), VectorIndex)` is therefore false
   until Task 18, and `test_storage_defaults_satisfy_protocols__MST_040` would fail. The plan
   names this hazard for `OriginalsStore` and `Maintenance` ("adding them here would fail it until
   then") but not for `VectorIndex`. I did not add stub methods (they would make `isinstance`
   pass on methods that do nothing). Instead `test_protocols.py` has
   `PENDING_METHODS = {"VectorIndex": <the seven>}`: the test checks that the default has every
   other protocol method, that the pending ones are a proper subset of the protocol's, and that
   none of them exists on the default yet. **Task 18 must delete the entry.** Once its methods
   exist the last check fails, and with the entry gone the full `isinstance` check applies again.
   The coordinator should confirm this, or pick stubs.
2. **Normalization pre-scales by the largest magnitude.** D-051: "Vectors are L2-normalized in
   float32 before the cast. A vector with a non-finite value or zero norm is never stored."
   `_normalized` divides by `max(|v|)` in float32 before computing the norm, so that the squares
   neither overflow (finite vectors with values near `1e20` would get an `inf` norm and become
   zero) nor underflow (non-zero vectors with tiny values would get a zero norm and be
   rejected). The result is the same unit vector, still computed in float32. A zero or
   non-finite check also runs after the cast, as the plan asks.
3. **`wanting` includes indexable artifacts** (after chunks, ordered by index id). STO-108: "An
   artifact's vector follows the rules of a chunk's: embedded by the embed job". The plan's
   wording on `wanting` names only chunks; `test_artifact_index_ids__STO_108` covers the
   artifact part.
4. **`coverage.share` is the chunks' share** (`with_vector / indexed`, 0.0 when nothing is
   indexed). STO-108: "The STO-105 coverage counts chunks and indexable artifacts separately."
   `truncated` and `delta_rows` count every non-orphan row of the space, chunks and artifacts
   both.
5. **`copy_vector` copies the stored blob**, not `StoredVector.vector`. `StoredVector` carries
   no fingerprint, and its `vector` is float32 (R1-F3). The method reads the source row by
   `embedding_id` for its space, raw bytes, hash and `truncated` flag, then replaces whatever row
   the target id has. This gives the same stored bytes in either dtype, as STO-102 asks ("the
   same vector and hash"). If the source row is gone, it raises `ValueError`. In the expected
   use (find, then copy in one transaction) this cannot happen.
6. **`ensure_space` follows the plan's rule literally**: `RuntimeError` only when another space
   is `active`. A corpus holding only a `building` or `retired` space cannot exist in P1, so the
   case is untested.
7. **`add` checks every row's length before writing any row.** The plan relies on the rollback.
   Checking first also keeps `rejected` untouched when the batch is refused.
8. **`get_vectors` and `find_vector` for an unknown fingerprint** return `{}` and `None`, which
   is "reported as missing" (STO-106). `add` for an unknown fingerprint raises `ValueError`.
9. **Performance note (not a defect in P1):** the "no non-orphan row" test reads `orphaned_at`
   from the table row, because the unique index (`model_fingerprint`, `chunk_seq`) does not hold
   that column. The authorizer test shows that `vector` is never named. For float32 vectors big
   enough to spill to overflow pages, though, this row read may have to walk the overflow chain.
   The schema is Task 4's; a covering index would be a later change.

Error classes (`embeddings.py` module docstring): `ValueError` (wrong length, unknown space,
`dim` mismatch, missing copy source) and `RuntimeError` (a second active space) are input or
programming errors, never retried. The caller's transaction rolls back on them. A non-finite or
zero-norm vector is no error: it is skipped and reported in `rejected` (fail that item, STO-167).
This part catches no errors.

## Not done

Nothing in Task 17's scope. Task 18 adds the file methods, the search part of the contract and
removes `PENDING_METHODS["VectorIndex"]`.
