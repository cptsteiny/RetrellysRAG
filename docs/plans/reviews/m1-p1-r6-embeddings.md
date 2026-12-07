# M1 P1 review R6: Embeddings in SQLite (Task 17)

Plan: `docs/plans/2026-11-29-m1-p1-storage-core.md`, Task 17. Commit `4ea462d`. Implementer
report: `docs/plans/reports/m1-p1-task-17.md`. Reviewer: `code-reviewer` (Opus, high).

Classes: **must-fix** (wrong behaviour, data loss, safety, a broken decision), **should-fix**
(a requirement not met or not really tested), **note** (a real defect with low impact, or a point
for the coordinator to settle).

Counts: must-fix 0, should-fix 2, note 3.

Probes were run from `tests/_review_r6/` (since deleted) against the committed code: query plans
captured with a trace callback and `EXPLAIN QUERY PLAN`, a mutant `_normalized` bound to the
contract suite, and two behaviour probes. 28 probe items ran, exit 0.

## R6-F1: Rejection of non-finite and zero-norm vectors is not on the protocol and not in the contract suite

| Field | Content |
|---|---|
| ID | R6-F1 |
| Class | should-fix (major) |
| Status | confirmed (probe) |
| Requirement | STO-100 ("A vector with a non-finite value or zero norm is never stored: the chunk gets no row and the embed job records it as failed (STO-167)"), D-051, STO-320 ("Each has a contract test suite every implementation must pass"), MST-040, STO-004 (callers use the protocols) |
| Where | `src/retrellysrag/storage/protocols.py:476` (`add` has no `rejected`); `src/retrellysrag/storage/embeddings.py:197-235`; `tests/storage/contracts/vector_index_contract.py:115-127` |
| Scenario | (a) A caller holding a `VectorIndex` (as STO-004 and MST-040 require; P3's embed job, Task 20's `add` calls) cannot ask which rows were rejected: `rejected` exists only on `SqliteVectorIndex`, and the return value is the list of *embedding* ids of stored rows, so a skipped row cannot be identified from it. The embed job therefore cannot "record it as failed" through the protocol. (b) A second backend that stores NaN or zero-norm vectors passes every contract test. |
| Evidence | Probe: a binding subclass of `TestVectorIndexDefault` with `embeddings._normalized` replaced by a mutant that normalizes but never rejects (`v / norm(v)`, NaN for the zero vector) passed all 12 contract tests (both `db_dtype` values); a companion probe confirmed the mutant really stores a row for the zero vector with `rejected == []`. Only `tests/storage/test_embeddings.py::test_vectors_normalized_then_cast__STO_100`, which is bound to the SQLite class, catches it. |
| Suggested fix | Add `*, rejected: list[int] \| None = None` to `VectorIndex.add` in `protocols.py` (or return the stored index ids), and add a contract test that NaN, inf and zero vectors get no row, are absent from `get_vectors` and appear in `rejected`, for both dtypes. |

## R6-F2: "Found by index with no read of `vector`" is not met: every lookup reads the table row that holds the vector

| Field | Content |
|---|---|
| ID | R6-F2 |
| Class | should-fix (major) |
| Status | confirmed (query plans); the cost at scale is reasoned, not measured |
| Requirement | STO-105 ("Chunks wanting a vector are those `indexed` with no non-orphan row for the fingerprint, found by index with no read of `vector`"), D-005 (about 1M chunks per corpus), STO-112 (pending rows known from STO-105 when a job starts) |
| Where | `src/retrellysrag/storage/embeddings.py:52-57` (`_HAS_VECTOR_SQL`), `:321-345` (`wanting`), `:347-378` (`coverage`); schema `src/retrellysrag/storage/migrations/corpus/0002_m1.sql:99-112`; test `tests/storage/test_embeddings.py:343-366` |
| Scenario | The test for "non-orphan" needs `orphaned_at`, which no index on the space holds (`embeddings_space_chunk` is `(model_fingerprint, chunk_seq)`; `embeddings_orphaned` is partial on `orphaned_at IS NOT NULL` and keyed by `orphaned_at` alone). So each correlated `EXISTS` reads the table row, and `orphaned_at` and `truncated` are declared *after* the `vector` BLOB. At 1M chunks `wanting` and `coverage` each read about 1M table rows (about 0.8 GB of pages at 384-d float16, 2 GB at 1024-d float16). For a float32 space of 1024 dimensions or more the row overflows a 4096-byte page and SQLite walks the overflow chain to reach `orphaned_at`. `coverage`'s last statement reads every non-orphan row of the space. `coverage` runs at `status`, `corpus_info` and job start. |
| Evidence | `EXPLAIN QUERY PLAN` of the statements `wanting` and `coverage` actually issue (captured with a trace callback): `SEARCH e USING INDEX embeddings_space_chunk (model_fingerprint=? AND chunk_seq=?)` for every correlated subquery (not `USING COVERING INDEX`), and `SEARCH embeddings USING INDEX embeddings_space_text (model_fingerprint=?)` for `SELECT count(*), SUM(truncated) ... WHERE orphaned_at IS NULL`, which then reads each row. The plan's authorizer test passes because the authorizer sees column names, not page reads, so it would pass with the requirement broken. The implementer's report (deviation 9) names the overflow case as a later change; the full-row read happens for every dtype, not only float32. |
| Suggested fix | In Task 4's script (amendable before the first release, STO-251), add a partial index `embeddings_live ON embeddings (model_fingerprint, chunk_seq, truncated) WHERE orphaned_at IS NULL` and write the `EXISTS` and the count so they use it (`orphaned_at IS NULL` in the query matches the partial index). Assert `USING COVERING INDEX` in the plans of `wanting` and `coverage` in the STO-105 test. |

## R6-F3: A rejected re-embedding leaves the old row serving, counted as embedded and never wanted again

| Field | Content |
|---|---|
| ID | R6-F3 |
| Class | note (minor); the spec reading is for the coordinator |
| Status | confirmed (probe) |
| Requirement | STO-100 ("the chunk gets no row and the embed job records it as failed"), STO-109, STO-105, STO-167 |
| Where | `src/retrellysrag/storage/embeddings.py:219-224` |
| Scenario | Chunk `a` has a non-orphan row for index text "old". Its index text changes (same `chunk_seq`, for example a new context prefix) and the new embedding comes back as NaN. `add` skips it and reports `a` in `rejected`, but leaves the old row: `coverage.with_vector` counts `a`, `wanting` omits it, so the embed job never retries it, while STO-167 records it as a failure. The row's `index_text_sha256` is the old text's. |
| Evidence | Probe: after the rejected `add`, `a` has one row (`embedding_id` 1, the old hash, `orphaned_at` null), `with_vector = 1`, `wanting = []`. |
| Suggested fix | Decide which reading holds: either a rejected replacement orphans (or deletes) the existing non-orphan row, so the chunk is wanted again and no stale vector serves; or keep the old vector serving (TIR-063) and state that STO-100's "gets no row" means "gets no new row". Test whichever is chosen. |

## R6-F4: A batch naming one index id twice returns an embedding id that no longer exists

| Field | Content |
|---|---|
| ID | R6-F4 |
| Class | note (minor) |
| Status | confirmed (probe) |
| Requirement | Task 17 interface ("embedding ids of the stored rows"), STO-109 |
| Where | `src/retrellysrag/storage/embeddings.py:218-235` |
| Scenario | `add(txn, fp, [row(a, v1), row(a, v2)])`: the second row replaces the first inside the same call, but both ids are returned. |
| Evidence | Probe: returned `[1, 2]`, stored `[2]`. A caller that uses the ids (a publish high-water, a run report count) gets one too many. |
| Suggested fix | Refuse a duplicate index id in one batch with `ValueError` before any write (the length check already runs first), or return only the ids of rows that survive. |

## R6-F5: The `space` reason cannot be chosen correctly by a caller, and its test asserts the test's own call

| Field | Content |
|---|---|
| ID | R6-F5 |
| Class | note |
| Status | confirmed (reasoning) |
| Requirement | STO-151 (a space created raises `space`; "A transaction that makes several of these changes raises the epoch once, with the reason of the first"), SR-19, STO-101, STO-104 |
| Where | `src/retrellysrag/storage/embeddings.py:142-170`; `tests/storage/test_embeddings.py:191-194` |
| Scenario | `ensure_space` returns the same `SpaceRecord` whether it created the row or found it, and the protocol has no read of a space. A caller (P3's embed job; no P1 caller exists) cannot tell whether to raise `space`. If it calls `ensure_space` inside an embed batch and always raises `space`, every batch reports `space` instead of `embeddings`; if it raises `embeddings`, the creating batch reports the wrong reason. The test asserts `last_reason == "space"` right after the test itself called `bump_epoch(txn, "space")`, so it would pass whatever the implementation did; what it does prove (the guard rolls back an unraised creation) is sound. |
| Evidence | `embeddings.py:151-155` returns `existing` with nothing to mark it as found; `test_embeddings.py:191-194`. |
| Suggested fix | Either return whether the space was created (a `created` flag or a separate `space(txn, fp) -> SpaceRecord \| None` read on the protocol), or document on `ensure_space` that it runs in its own transaction and the caller always raises `space` there (an extra raise for an existing space is harmless). Record the choice before P3's embed job is planned. |

## Deviations in the implementer's report

| # | Deviation | Verdict |
|---|---|---|
| 1 | `PENDING_METHODS` in `test_protocols.py` | Sound. The other eight methods are checked, the pending set must be a proper subset, and the test fails once Task 18 adds any pending method, so the entry cannot be left behind. Stubs would have made `isinstance` true on methods that do nothing. Task 18 must remove the entry (the test forces it) |
| 2 | Scaling by the largest magnitude before normalizing | Sound and within D-051: still float32 throughout, the same unit vector, and it avoids a false zero norm (`1e-30` values) and an overflowed norm (`1e20` values) |
| 3 | `wanting` includes indexable artifacts | Sound: STO-108 ("embedded by the embed job") |
| 4 | `coverage.share` counts chunks only | Sound: STO-108 counts artifacts separately |
| 5 | `copy_vector` copies the stored bytes | Sound: same space, same dtype, same bytes and hash as STO-102 asks; a float16 to float32 to float16 trip would be exact anyway |
| 6 | `ensure_space` refuses only when another space is `active` | Acceptable for P1; M3 settles `building` and `retired` |
| 7 | Lengths checked before any write | Sound |
| 8 | Unknown fingerprint: `{}` and `None` from reads, `ValueError` from `add` | Sound (STO-106 "reported as missing") |
| 9 | Reading `orphaned_at` from the row | Not only a float32 overflow matter; see R6-F2 |

## Checked and found sound

- D-051 order: normalize in float32, then cast; non-finite and zero-norm checks before and after the cast; `1e5` values stored finite in float16 (the test fails with the cast first). Explicit little-endian dtypes everywhere.
- STO-109 and STO-120: `add` and `copy_vector` delete then insert, so an orphan is never revived and every replacement gets a new `AUTOINCREMENT` id above all earlier ones; `copy_vector` reads its source before deleting, so a chunk's own orphan copies back correctly; the reader-snapshot test shows the old vector serving until commit.
- STO-103: `orphan` covers every space and keeps the first `orphaned_at`; orphans are hidden from `get_vectors`, `coverage` and the non-orphan check, and still found by `find_vector`.
- STO-104: the fenced batch (no lease, a stale generation), the all-or-nothing batch on a bad length, and the guard rollback without a raise.
- STO-106 and R1-F3: every vector returned is float32 `bytes` for both `db_dtype` values (contract suite parametrized over both; `unpack` checks the length).
- STO-320 and MST-041: no NumPy value in any return (the contract's `_builtin_only` walk, which refuses a planted foreign type); NumPy is imported only in `embeddings.py` among `src/` modules; `import retrellysrag.storage` stays cheap (lazy `_load`).
- STO-108: artifact ids `2**62 + artifact_seq` stored, found, copied, counted apart, orphaned when no longer `valid`; a valid artifact of a non-indexed kind is ignored.
- `data.vectors.db_dtype` is a user-layer key only (spec 12, layers `U`), so reading it from the process snapshot at space creation is correct, and the space keeps it for life (tested both ways).
- Error classes: `ValueError` and `RuntimeError` are input or programming errors the caller's transaction rolls back on; nothing here catches an error; no message carries document text, query text or a path.

## Audit (coordinator, 2026-12-01)

| Finding | Outcome |
|---|---|
| R6-F1 | Confirmed. Fix now in fix batch FB-3: `rejected` added to the `VectorIndex.add` protocol as a keyword with a default; the contract suite tests rejection for both dtypes |
| R6-F2 | Confirmed (by plan reading). Fix now in FB-3: a partial covering index amended into `0002_m1.sql` (allowed until P7 freezes it, STO-251); the STO-105 test asserts a covering index in each plan |
| R6-F3 | Decided by STO-100 ("the chunk gets no row"): a refused re-embed orphans the existing row in the same call. Fix now in FB-3 |
| R6-F4 | Confirmed. Fix now in FB-3: a duplicate index id in a batch raises `ValueError` before any write |
| R6-F5 | Confirmed. Fix now in FB-3: the smallest change that lets a caller tell when a space was created, so the epoch is raised with reason `space` exactly then (SR-19) |
| Deviations 1 to 9 | Accepted, as the reviewer judged |

## Re-review of FB-3 (commit 15d2368, 2026-12-02)

Reviewer: `code-reviewer`. Method: the fix diff and report `docs/plans/reports/m1-p1-fb-3.md` read against STO-100, STO-101, STO-105, STO-109, STO-151, STO-251, STO-320 and SR-19. Red run repeated: the three test files of 15d2368 copied into a scratch worktree at `15d2368^`: `12 failed, 117 passed`, the same 12 as the report. Mutations of the fixed code, each caught: no orphaning on a refused vector; orphaning in every space instead of the one space; `created` appended when an existing space is found. Worktrees removed.

| Finding | Verdict |
|---|---|
| R6-F1 | Resolved. `rejected` is on `VectorIndex.add` as keyword-only, default `None`. The contract tests NaN, inf and zero for both dtypes. The report's non-rejecting probe backend fails it; the current SQLite class passes it, as expected |
| R6-F2 | Resolved. The partial index `embeddings_live (model_fingerprint, chunk_seq, truncated, orphaned_at) WHERE orphaned_at IS NULL` is covering. The STO-105 test asserts `USING COVERING INDEX embeddings_live` on every `embeddings` search of the statements `wanting` and `coverage` really issue, and checks that all of them were captured. The test fails on the old code. Deviation 2 (the fourth column, `INDEXED BY`) is sound: see FB3-F1 for what happens if the index is missing |
| R6-F3 | Resolved, as the audit decided: the non-orphan row of the refused id is orphaned in that space only. The test fails under both mutations. The spec 02 catalogue row and the narrowing of TIR-063 are already in the kickoff's end-of-P1 clarifications |
| R6-F4 | Resolved. A duplicate id is refused with `ValueError` in the pre-write pass, and the test shows no row written |
| R6-F5 | Resolved. `created` is appended only by the call that inserts the space. The caller-pattern test raises `space` exactly once, then `embeddings`. It fails on the old code and under the found-too mutation |

### FB3-F1 `INDEXED BY` turns a missing `embeddings_live` into an unclassified `OperationalError`

| Field | Content |
|---|---|
| Class | note |
| Status | confirmed (reading: SQLite fails to prepare a statement whose `INDEXED BY` names a missing index, with `no such index`) |
| Requirement | STO-251 (hash check of applied scripts); STO-255 (later table rebuilds); "Error classes at boundaries" |
| Where | `src/retrellysrag/storage/embeddings.py:61`, `:393` |
| Scenario | The STO-251 hash check refuses a tampered or older `0002_m1.sql` with `STO_MIGRATION_FAILED`, so a corpus built by the runner always has the index. Two cases remain. A later migration (M3 or later) may rebuild `embeddings` (STO-255) without recreating `embeddings_live`. Or a hand edit or a `doctor` repair may drop it. In either case `wanting` and `coverage` raise `sqlite3.OperationalError: no such index: embeddings_live`, and `translate` passes it through unmapped at `status`, `corpus_info` and job start |
| Evidence | `translate` (`storage/sqlite.py`) maps only full, corrupt and busy errors. Loud failure is better than the silent full-row read the index replaced, so this is not a defect today |
| Suggested fix | When a later migration rebuilds `embeddings`, its schema test lists `embeddings_live`, as `test_m1_schema.py` does now. Nothing to change in P1 |

### FB3-F2 A batch whose only change is an orphaning needs the caller's epoch raise too

| Field | Content |
|---|---|
| Class | note (for P3's embed job plan) |
| Status | confirmed (reading) |
| Requirement | STO-104, STO-151 (a visible change without a raise is rolled back by the guard), STO-167 |
| Where | `src/retrellysrag/storage/embeddings.py:242-252`; `storage/corpus.py:336-342` (`visible_change`) |
| Scenario | Every vector in a batch is refused, and one of their ids had a live row. `add` returns `[]` but has updated `embeddings`. An embed job that raises `embeddings` only when the returned ids are non-empty gets its commit refused by the guard, which rolls back the orphaning and the STO-167 failure records written in the same transaction |
| Evidence | The `UPDATE embeddings SET orphaned_at` marks `visible_change` whatever `add` returns. The docstring says "the caller's epoch raise covers the orphaning", but says nothing about an empty return |
| Suggested fix | Tell P3's embed job to raise `embeddings` when the returned ids or `rejected` are non-empty, and add one sentence to the `add` docstring |

Sound: the duplicate-id and length checks run before any write. The orphaning `UPDATE` binds the same space and keeps the first `orphaned_at` (`orphaned_at IS NULL`). The new partial index adds no read of `vector`. The protocol's method set is unchanged, so `VECTOR_INDEX_M1_METHODS` still pins it.

## Audit of the FB-3 re-review (coordinator, 2026-12-02)

| Finding | Outcome |
|---|---|
| R6-F1 to F5 | Closed |
| FB3-F1 `INDEXED BY` on a missing `embeddings_live` | Note kept: a later migration that rebuilds `embeddings` must recreate the index (kickoff deferred list) |
| FB3-F2 a batch with only orphanings needs the caller's epoch raise | Placed in P3's embed job: raise `embeddings` when the returned ids or `rejected` are non-empty |

R6 is closed.
