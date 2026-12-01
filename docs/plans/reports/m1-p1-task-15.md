# M1 P1 Task 15 report: derived artifacts

| | |
|---|---|
| Task | Task 15 of `docs/plans/2026-11-29-m1-p1-storage-core.md` (wave 2) |
| Status | done; not committed (the coordinator commits) |

## Files

- Created: `src/retrellysrag/storage/artifacts.py`, `tests/storage/test_artifacts.py`.
- Nothing else touched.

## Requirement IDs covered by passing tests

DAT-140, DAT-141, DAT-142, DAT-143, DAT-144, DAT-145, DAT-146, DAT-163, DAT-164, DAT-165
(repository level), STO-108, TIR-029 (the grounding chunk and the context prefix lookup), MST-041
(the module opens no transaction).

## Red run (test first)

Before `artifacts.py` existed:

```
$ timeout 300 uv run pytest tests/storage/test_artifacts.py -x -q
ERROR collecting tests/storage/test_artifacts.py
E   ImportError: cannot import name 'artifacts' from 'retrellysrag.storage'
1 error in 0.07s
```

(The plan expects `ModuleNotFoundError`; the import of a missing submodule from the package
reports `ImportError`, same cause.) The first run with the code gave 21 passed, 1 failed: my
test `test_create_refuses_an_artifact_id_that_does_not_match__DAT_146` called `create` for the
mismatching artifact without `item_key`, so the id derived with no key matched. That was a test
fault, not a code fault; the test now passes `item_key="k1"` for the mismatching artifact (it is
refused) and adds an artifact built with key `k2` that is refused when `create` is not given
the key.

## What was built

`storage/artifacts.py`: `INDEX_ID_BASE`, `index_id_of`, `input_fingerprint` (D-109 bytes) and
`ArtifactRepo` with the plan's methods. Notes on the implementation:

- `create`: validation first (no link, a link naming another id, `artifact_id` not equal to
  `model.ids.artifact_id(kind, distinct input ids, generator fingerprint, item_key)`, wrong
  `input_fingerprint`), all `ValueError` before any write. Then a plain `INSERT` into
  `derived_artifacts` and `derivation_links`, and the new high written to
  `corpus_meta.artifact_seq_high` in the same transaction. A second `create` of an id fails with
  `sqlite3.IntegrityError` and changes nothing.
- R1-F4: no `INSERT OR REPLACE` and no upsert on `derived_artifacts`; every `UPDATE` leaves the
  fixed columns out. A test scans the source for `OR REPLACE`, `REPLACE INTO` and `ON CONFLICT`
  (the one upsert is the `corpus_meta` high row). Setting the same status twice works.
- R1-F9: nothing is keyed or deduplicated by a record. `get` returns the generator `parameters`
  as a read-only `MappingProxyType`.
- `dependents`: recursive CTE with `UNION`, seeds and roles passed as one JSON parameter each
  (`json_each`), so a lost set of 40,000 inputs stays under SQLite's variable limit (tested).
  Result sorted.
- `recompute_input_fingerprint`: current hash from `chunks.text_sha256` or a non-tombstoned
  artifact's `text_sha256`; `None` for an unknown artifact, a missing or tombstoned input, or an
  artifact with no links. A `stale` input artifact still counts.
- `grounding_chunk` counts only `support` links to chunks placed in a version with
  `status = 'current'`, lowest ordinal, ties by `chunk_id`.
- Error classes: the repository catches nothing. `ValueError` means a caller bug (refused input),
  `LookupError` an unknown id, `TypeError` a write method over a read transaction, and
  `sqlite3` errors propagate so the caller's transaction rolls back (tested for `Boom` after
  `create`: neither row nor raised high remains, SR-16).

## Deviations and assumptions

1. **`artifact.artifact_seq` is ignored by `create`.** Spec 02 STO-108: "A new artifact's
   `artifact_seq` is `corpus_meta.artifact_seq_high` + 1". The record's field is `None` until
   stored (`model/data.py`); a caller-supplied value is overridden, tested.
2. **`rewrite` also clears `invalidated_at` and `invalid_reason`.** The plan lists `text`,
   `text_sha256`, `generated_at` and `status = 'valid'` (DAT-165). `set_status` clears those two
   for `valid` (plan rule), so a `valid` row left holding an invalidation would contradict it.
   Neither is in the trigger's fixed list.
3. **`set_status(..., "valid")` raises `ValueError` on an artifact whose `text` is null** (a
   tombstoned one); the plan does not say. It protects the invariant "text is null only when
   tombstoned"; `rewrite` is the route back. `LookupError` for an unknown id in `set_status` and
   `rewrite`. If Task 20 needs `valid` on a tombstoned row it must call `rewrite`.
4. **`corpus_uid` of a returned `DerivedArtifact`** is read from `corpus_meta.corpus_uid` (the
   table has no such column).
5. **`returnable` takes `stale_derived` values `exclude` or `flag` only**; anything else raises
   `ValueError`.
6. **`index_id` and `resolve_index_id`**: an unknown artifact, a negative id (the -1 tombstone),
   or an id with no row raises `LookupError`.
7. The `INSERT` into `corpus_meta` for the high uses `ON CONFLICT (key) DO UPDATE` (the row is
   seeded by the M1 migration; the fallback when it is absent is `MAX(artifact_seq)`). This is an
   upsert on `corpus_meta`, not on `derived_artifacts`.
8. Chunk, version and placement rows are seeded in tests with direct SQL, as the plan says; the
   tests therefore do not wait for Task 14. `tests/storage/test_chunks.py` and
   `storage/chunks.py` appeared in the tree from Task 14; I did not touch them.

## Commands and results

| Command | Result |
|---|---|
| `timeout 600 uv run pytest tests/storage/test_artifacts.py -q` (Python 3.13) | 22 passed, exit 0 |
| `timeout 900 uv run --isolated --python 3.12 pytest tests/storage/test_artifacts.py -q` | 22 passed, exit 0 |
| `timeout 900 uv run pytest tests/storage/test_protocols.py tests/storage/test_m1_schema.py -q` | 85 passed, exit 0 |
| `timeout 600 uv run pytest tests/tools tests/docs -q` | 320 passed, exit 0 |
| `uv run ruff format` and `uv run ruff check` on the two files | clean, exit 0 |

I did not run the whole suite (other agents work in the tree); the coordinator runs it before the
commit.

## Not done

Nothing in the task is left. Not mine, noted for the coordinator: R1-F5 (`input_fingerprint` is
frozen for a same-id regeneration whose artifact input changed) stays latent until M6; the
repository does not address it.
