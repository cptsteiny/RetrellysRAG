# M1 P1 Task 18: Vector files and exact search

Plan: `docs/plans/2026-11-29-m1-p1-storage-core.md`, Task 18. Not committed (per dispatch).
Inputs: Task 8 + FB-6 (R5 closed), Task 17 + FB-3 (R6 closed).

## Files

| File | Change |
|---|---|
| `src/retrellysrag/storage/vecfile.py` | New. Layout, `read_counters`, the mapping cache `CACHE`, exact search, append, tombstone, rebuild, collectors, `delete_space`, `vector_file_checks`, `enqueue_rebuild`, the write lock and the release hook |
| `src/retrellysrag/storage/embeddings.py` | The seven Task 18 methods of `SqliteVectorIndex` delegate to `vecfile`; `coverage` fills `file_rows`, `file_live_rows`, `delta_rows` from a usable file; `hardware.max_open_vector_files` read once at construction |
| `src/retrellysrag/storage/jobs.py` | The three names only: `PRIORITY_NORMAL`, `PRIORITY_BACKGROUND`, `row_estimate` (the plan's ownership table gives `jobs.py` to Task 18 in wave 4) |
| `tests/storage/test_vecfile.py` | New. 39 tests |
| `tests/support/vec_writer.py` | New. Child process: `append-loop`, `read-loop`, `hold`, `publish-odd`, `lease` (interactive; runner commands include `publish-stall` and `rebuild-stall`) |
| `tests/storage/contracts/vector_index_contract.py` | The search part: `VectorIndexSearchContract` (mixed into `VectorIndexContract`) with `test_contract_search_exact__STO_121`, `test_contract_search_allowed__STO_121`, `test_contract_publish_then_search__STO_111`; a sixth binding fixture `lease_token` |
| `tests/storage/test_protocols.py` | `PENDING_METHODS` deleted, with its branch; the defaults test is back to the full `isinstance` check plus a callable check of every protocol method; the `lease_token` fixture of `TestVectorIndexDefault` |

## Requirements covered by passing tests

STO-107, STO-110, STO-111, STO-112, STO-113, STO-114, STO-115, STO-116, STO-117, STO-120, STO-121,
STO-122, STO-123, STO-125, STO-195 (M1 part), STO-198 (M1 part), STO-230 (M1 part), STO-288 (the
vector-file part), STO-343 (choice 2), TIR-028 (the rebuild job's class, priority and estimate),
MST-040 (full `isinstance` of the default `VectorIndex`), and in the contract suite STO-111 and
STO-121 for both `db_dtype` values.

## Red run (Step 2)

Tests written first, no `vecfile.py`, no Task 18 methods, no `jobs.py` names:

`timeout 300 uv run pytest tests/storage/test_vecfile.py -q` (exit 2)

```
tests/storage/test_vecfile.py:41: in <module>
    from retrellysrag.storage import vecfile
E   ImportError: cannot import name 'vecfile' from 'retrellysrag.storage'
ERROR tests/storage/test_vecfile.py
1 error in 0.08s
```

`timeout 300 uv run pytest tests/storage/test_protocols.py -q -k "VectorIndex and (search or publish)"` (exit 1)

```
E               AttributeError: 'SqliteVectorIndex' object has no attribute 'search_dense'
E       AttributeError: 'SqliteVectorIndex' object has no attribute 'publish'
FAILED tests/storage/test_protocols.py::TestVectorIndexDefault::test_contract_search_exact__STO_121[float16]
FAILED tests/storage/test_protocols.py::TestVectorIndexDefault::test_contract_search_exact__STO_121[float32]
FAILED tests/storage/test_protocols.py::TestVectorIndexDefault::test_contract_search_allowed__STO_121[float16]
FAILED tests/storage/test_protocols.py::TestVectorIndexDefault::test_contract_search_allowed__STO_121[float32]
FAILED tests/storage/test_protocols.py::TestVectorIndexDefault::test_contract_publish_then_search__STO_111[float16]
FAILED tests/storage/test_protocols.py::TestVectorIndexDefault::test_contract_publish_then_search__STO_111[float32]
6 failed, 104 deselected in 0.53s
```

### Tests added after the first green run, each shown to bite

All the plan's tests passed at the first full run, so I checked that the guard tests fail when
the guard is removed (one mutation of `vecfile.py` at a time, the file restored after each, `cmp`
confirmed):

| Mutation | Tests that failed |
|---|---|
| no `before_lock_release` hook registered | `test_release_hook_registered_once__STO_343`, `test_resumed_lock_owner_append_leaves_file_correct__STO_343__STO_195`, `test_lock_not_freed_during_a_file_write__STO_343__STO_198` |
| `write_lock` a plain `threading.Lock` | `test_write_lock_reentrant_for_release_on_writer_thread__STO_343` (R5-F6) |
| the re-check under the write lock removed | `test_mutation_step_rechecks_under_the_write_lock__STO_343` (added for this: no plan test isolated it) |
| `read_counters` ignores an odd `seq` | `test_read_counters_refuses_odd_and_unequal_seq__STO_111`, `test_writer_killed_between_publishing_writes_leaves_seq_odd__STO_111` |
| `_confirm` keeps a file candidate above `high_water` | survived at first (see below); after adding a direct `_confirm` assertion to `test_candidates_confirmed_and_rescored__STO_117`, it fails |

The `high_water` drop of STO-117 cannot change a result: a file candidate whose current row is in
the delta is rescored from that same SQLite row, so its score equals the delta's, and the merge by
index id lists it once. The plan states the drop, so the test now asserts it on `_confirm`.

## Commands run and results

Other agents had uncommitted work in the tree (`corpus.py`, `originals.py` and their tests,
`test_epoch_guard_m1.py`), so I ran my own directories, not the whole suite. All on macOS.

| Command | Result |
|---|---|
| `timeout 900 uv run pytest tests/storage -q -p no:cacheprovider` (3.13) | exit 0, `723 passed, 1 deselected in 425.59s` |
| `timeout 1200 uv run --isolated --python 3.12 pytest tests/storage -q -p no:cacheprovider` | exit 0, `723 passed, 1 deselected in 427.76s` |
| `timeout 900 uv run pytest tests/storage/test_vecfile.py tests/storage/test_protocols.py tests/storage/test_embeddings.py -q -p no:cacheprovider` (3.13; re-run after the last edit to test (e)'s Windows branch) | exit 0, `163 passed in 40.56s` |
| `timeout 600 uv run pytest tests/tiers -q -p no:cacheprovider` (Task 19 uses `VectorIndex`) | exit 0, `12 passed` |
| `uv run ruff check` (whole repo) | exit 0, `All checks passed!` |
| `uv run ruff format --check` on the seven files | exit 0, `7 files already formatted` |

Timings: the five STO-343 process tests take 3 to 7.5 s each (about 25 s together). The
seq-protocol probe (100,000 publications) takes under 1 s on this machine.

## Error classes at the boundaries (implementer step 5)

Written in the `vecfile.py` module docstring and tested:

| Boundary | Error | Class | Test |
|---|---|---|---|
| append (`publish`, the checks) | `OSError(ENOSPC)` | logged at error, swallowed; counters unchanged; next `publish` retries | `test_append_disk_full_retried_at_next_publish__STO_111__STO_288` |
| append | `OSError(EIO)` before `seq + 1` | logged at error (corpus, fingerprint, errno), rest of the publish skipped, counters unchanged | `test_append_io_error_skips_the_publish__STO_111__STO_115` |
| append | `OSError(EIO)` at `seq + 2` | `seq` left odd: no further write, search falls back with `STO_VECTOR_FILE_INVALID`, the checks enqueue one rebuild | same test |
| tombstone | `OSError(EIO)` on a `-1` write | logged, `live_count` unchanged, confirmation drops the row | same test |
| any step | `LeaseLost` from `fence_check` | raised (give the lease up) | `test_lock_not_freed_during_a_file_write__STO_343__STO_198`, `test_file_write_renews_a_stale_heartbeat_first__STO_198` |
| any step | `os_lock_held` false under the lock | nothing written, no error | `test_mutation_step_rechecks_under_the_write_lock__STO_343` |
| `rebuild` | lock lost between batches or before the rename, or writes not allowed | `FileWritesStopped` (not `LeaseLost`), `.tmp` left | `test_rebuild_stopped_without_the_lock_raises_file_writes_stopped__STO_113`, test (e) |
| `rebuild` | error after the rename | file above the current generation left, error raised | `test_rebuild_from_sqlite_reproduces_vectors__STO_113__STO_104` |
| `rebuild` | swap without the epoch raise | `RuntimeError`, `file_generation` unchanged | `test_swap_without_epoch_raise_is_refused__STO_113` |
| collectors | sharing error | kept, warning, retried | `test_mapped_generation_unlink_by_platform__STO_116` (Windows branch), test (e) Windows variant |
| `search_dense` | unusable file | notice, SQLite rows, one rebuild | `test_invalid_header_falls_back_and_queues_one_rebuild__STO_110` |
| `rebuild` disk full | `STO_DISK_FULL` raised after its `.tmp` is removed | code path only: **not tested** (see "Not completed") | none |

## Deviations and assumptions

1. **`write_lock` returns a `threading.RLock`**, not a `threading.Lock` (plan Interfaces:
   `def write_lock(corpus_uid: str) -> threading.Lock`). R5-F6: "a hook may run on any thread that
   finds the loss, so the write-lock hook must be reentrant for its owning thread". No step makes
   a database write, calls the verifier or calls `release()` while holding it; reentrance is the
   second line of defence.
2. **`enqueue_rebuild` inserts the `jobs` row itself**, in one write transaction with the
   "none queued, running or paused" check, instead of calling `SqliteJobQueue.enqueue` (plan:
   "Every `rebuild_vector_file` job ... goes through `enqueue_rebuild`"; `enqueue` opens its own
   transaction, so check-then-enqueue through it would race between processes). The row matches
   what `enqueue` writes for a `free` job without consent. The estimate counts non-orphan rows in
   that transaction's snapshot, not the caller's (plan: "counted in the caller's snapshot").
3. **A search requests its rebuild through a second write connection.** The caller's read
   transaction cannot write. It first checks for a pending job in the caller's snapshot, so a
   pending job costs no open. A failure is logged at warning and the search answers anyway.
4. **`rebuild` raises `FileWritesStopped` when writes are not allowed at its start** (plan:
   "Otherwise they write no file and return"). A rebuild must return a `RebuildReport`, and
   returning one for a file not written would let the job succeed. A holder without the lock does
   not claim the kind anyway (STO-111).
5. **`publish` without allowed writes returns before its no-file and no-room enqueues.** The
   plan lists both under "It enqueues one `rebuild_vector_file` job ..." without saying whether
   a holder without the lock enqueues. The lock holder's checks enqueue for a file without room.
6. **Tombstone rule for an id with two file rows** (STO-109 replace, then a publish): a file row
   is tombstoned when its id has no non-orphan row, or that row's `embedding_id` is above the
   file's `high_water`; otherwise every row of that id except the last is tombstoned. Plan:
   "`tombstone` writes -1 at their rows". Writing -1 at every row of a replaced-then-published id
   would remove its current vector from the file while that vector is at or below `high_water`, so
   it would be in neither file nor delta. With this rule, `tombstone` of an id that still has its
   only, filed row (called before its commit) writes nothing; the test checks this.
   `tombstone_stale_ids` uses the same rule, so it also tombstones superseded duplicates (the test
   has none, so "exactly those" still holds).
7. **The `_between_batches` seam takes `(path, batch_index)`** (plan: `_between_batches()`), so
   the child can print its `.tmp` path and stall before batch 2. Other seams as named:
   `_before_file_write()`, `_write_counters(fh, seq, counters)`, `_write_at(fh, offset, data)`
   (added: the error-injection point), `_confirm(txn, fp, db_dtype, high_water, candidates, q)`,
   `_read_batch(...)` (the batch-read spy).
8. **`vec_writer` interface.** The plan names top-level `publish-stall <data home> <corpus uid>`
   and `rebuild-stall ...`. They are runner commands of one interactive `lease <data home>
   <corpus uid> <fingerprint>` mode, which also takes `acquire`, `commit`, `orphan`, `build`,
   `publish`, so the tests can set up A's state before the stall. A `publish-odd` subcommand
   serves the killed-writer test.
9. **A vector file needs a 16-hex fingerprint** (MOD-240; spec 02 header field 64: "The 16 hex
   digits of the model fingerprint as 8 bytes"). `rebuild` raises `ValueError` otherwise.
   The contract's `FP` is still `"c" * 64`, and its binding holds no `worker.lock`, so the
   contract's search tests cover the SQLite path for the default binding. File-backed search is
   covered by `test_vecfile.py`.
10. **Header validity checks more than the plan lists.** In addition to the listed fields it
    checks `dim` against the space row, `capacity_rows > 0`, the `ids_offset` formula, the file
    length and `flags` bit 0. Counters are also refused when `live_count <= row_count <=
    capacity_rows` does not hold. Both cases read as `STO_VECTOR_FILE_INVALID`.
11. **A retired space's file is never appended to or tombstoned** (STO-118), and the checks skip
    retired spaces.
12. **`delete_space` deletes no `ann_indexes` rows.** The M1 schema has no such table (M7).
13. **Private access:** `vecfile` reads configuration through the store's `_cfg`, because the
    plan's signatures pass only the store. `delete_space` and `vector_file_checks` need it.
14. **`on_epoch_change`** marks the corpus's mappings. The next search re-reads that file's
    header by plain I/O and keeps the mapping when the header is unchanged. A new generation is
    detected from the space row by every search anyway.
15. **Test data shortcuts:** STO-122 (100,000 x 64) and the no-room part of the checks test insert
    `embeddings` rows by SQL, not through `add`.
16. **R1-F8 clamps.** `rebuild_batch_rows`, `search_block_rows` and `max_open_vector_files` are
    clamped to at least 1 where read (`test_batch_keys_zero_clamped_to_one__STO_113__STO_123`).
    `sqlite_scan_rows`, `delta_max_rows`, `headroom_pct` and `compact_tombstone_pct` are
    thresholds where 0 has a meaning (the tests use `sqlite_scan_rows = 0`), so they are not
    clamped.

## Not completed, or not verified

- **Windows and Linux not run.** Only macOS (3.13 and 3.12) ran here. Two branches run only on
  Windows: the sharing-error branch of `test_mapped_generation_unlink_by_platform__STO_116`, and
  the "A alive with its handle open" variant of test (e). Neither has executed anywhere. CI is
  their first run.
- **`rebuild` under disk full** (`.tmp` removed, `STO_DISK_FULL` raised) has no test. The plan
  lists no test for it; the code path is written.
- The seq-protocol probe prints its counts with `print` and a `warning` log line. Pytest shows
  them only for a failing test or with `-s`. Local run (macOS):
  `{'accepted': 1051222, 'retried': 3265873, 'mixed': 0, 'unwritten': 0}`.
