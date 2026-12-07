# M1 P1 review R1: schema and interfaces (Tasks 4 and 5, and commit 05abb93)

| | |
|---|---|
| Unit | R1 of `docs/plans/2026-11-29-m1-p1-storage-core.md`: Task 4 (805f0ae), Task 5 (9ad5e2d), the storage code table (05abb93) |
| Reviewer | `code-reviewer`, 2026-11-30 |
| Standard | Spec 02 (sections 3, 5, 6, 11, 14, 18, 20), spec 01 (sections 2 to 4, 8.1), spec 15 SEC-220, decision log D-001 to D-109, the plan's Global Constraints, Interfaces, choice 4 and error boundaries |
| Probes | `tests/_review_r1/test_probes.py` (7 probes, macOS, Python 3.13), run and deleted; a scratchpad script for the `readonly_shm` check, deleted |
| Result | 0 must-fix, 3 should-fix, 6 notes |

Classes: **must-fix** = wrong behaviour, data loss, safety or a broken decision; **should-fix** =
a requirement not met or not really tested; **note** = a real but low-impact defect, or a point
for a later task or a spec edit.

## R1-F1 Read-path probe errors take the wrong class (swallowed BUSY; raw I/O error, no STO-341 retry)

| Field | Content |
|---|---|
| ID | R1-F1 |
| Class | should-fix (severity major) |
| Status | confirmed (probes 1 and 2) |
| Requirement | Spec 02 section 14 read path (choice 4: "No feature then runs against a schema that lacks its tables"); STO-341 ("The first open of a database after a process holding it was killed retries an open that fails with a disk I/O or sharing error ... After that budget the error is `STO_DB_BUSY`"); MST-100 error contract; plan "Error boundaries" (choice 4 rows) |
| Where | `src/retrellysrag/storage/corpus.py:203-206` (`except RagError: return`); `src/retrellysrag/storage/migrate.py:178-199` (`_probe_through_wal` uses a bare `sqlite3.connect`, no `_open_with_retry`, `translate` returns None for IOERR) |
| Scenario | (a) A Windows host kills the server mid-write (normal on host exit), leaving a non-empty `-wal`. The plugin is upgraded; the first query does an ordinary read open of the now-older corpus. `probe_version` takes the WAL branch, its read-only connection hits the post-crash `disk I/O error` that STO-341 exists for, and `translate` maps nothing, so a raw `sqlite3.OperationalError` leaves `SqliteCorpusStore.open` with no catalogue code and no retry. The same happens on the report-only read (`status`, the session-start hook). (b) If the probe instead raises a `RagError` other than `STO_NOT_OUR_DB` (for example `STO_DB_BUSY` from `translate` after the probe connection's 5 s default busy wait), `_migrate_before_read` returns as if the file were missing or foreign. `open_for_read(migrate=True)` then opens the version-1 database as it is, and the first read of an M1 table fails with a raw `no such table`. That is exactly what choice 4 is meant to prevent |
| Evidence | Probe 1: with `corpus.probe_version` raising `STO_DB_BUSY`, `SqliteCorpusStore.open(older, "read")` returned a store, the file stayed at version 1, and `SELECT count(*) FROM corpus_settings` raised `sqlite3.OperationalError: no such table`. Probe 2: with a non-empty `-wal` and the first `uri=True` connect raising `OperationalError("disk I/O error")`, both the ordinary and the `migrate=False` open raised the raw `sqlite3.OperationalError` (not a `RagError`) after exactly one attempt. `inspect_database` and `connect` retry the same error (`sqlite.py:253`). Task 7 (fbade10) added the retry to those two but not to the probe, so the gap falls between R1 and R2 |
| Suggested fix | Run `_probe_through_wal`'s connection through `_open_with_retry` (and translate the result as `inspect_database` does). In `_migrate_before_read`, catch only `STO_NOT_OUR_DB` and let every other error propagate with its own code. Unverified extra: `Path.resolve().as_uri()` gives a `file://server/share/...` URI for a UNC path, and on Windows `resolve` turns a mapped network drive into one. SQLite refuses a URI authority other than `localhost`, so such a corpus with a non-empty `-wal` would fail the probe. A Windows CI test with a `\\?\` or UNC path would settle it |

## R1-F2 A report-only read changes `-shm` after a crash and creates a missing `-shm`

| Field | Content |
|---|---|
| ID | R1-F2 |
| Class | should-fix (severity minor) |
| Status | confirmed (probe 3; scratch check of the fix) |
| Requirement | Spec 02 section 14 tests: a report-only read "leaves `corpus.db` byte for byte unchanged, creates, changes or removes no file in the corpus directory (no `-wal`, `-shm`, `migrate.lock` write or backup copy)"; RR-1 |
| Where | `src/retrellysrag/storage/migrate.py:180` (`?mode=ro` only); the test is relaxed by Task 4 deviation 8 (`tests/storage/test_m1_schema.py`, the WAL branch of `test_report_only_read_leaves_older_corpus_unchanged__STO_253` compares names only) |
| Scenario | A process writing the older corpus was killed (`-wal` non-empty, no connection open). `status` does a report-only read. The `mode=ro` connection is the first after the crash, so it rebuilds the wal-index and writes `corpus.db-shm`. If the `-shm` file is absent (a copy or sync that left it out), the probe creates it. Both break the spec's stated test |
| Evidence | Probe 3: after a child wrote with `wal_autocheckpoint = 0` and called `os._exit`, the report-only open raised `MigrationPending` and `corpus.db-shm` content and mtime changed. With `-shm` deleted, the probe recreated it. A scratch check on SQLite 3.53.1 (macOS): `?mode=ro&readonly_shm=1` read the WAL-only `user_version` correctly and left `-wal` and `-shm` byte-identical. With `-shm` missing it failed `unable to open database file` instead of creating the file |
| Suggested fix | Add `readonly_shm=1` to the probe URI, and decide what a missing `-shm` means (report the corpus as pending, or fall back to the header). Then restore the full listing comparison in the WAL branch of the test. Otherwise, record deviation 8 as an agreed spec 02 wording change. Windows behaviour of `readonly_shm` is unverified |

## R1-F3 `StoredVector.vector` "as stored" contradicts the protocol byte rule

| Field | Content |
|---|---|
| ID | R1-F3 |
| Class | should-fix (severity minor; settle before Task 17, wave 3) |
| Status | confirmed (reading) |
| Requirement | Plan Global Constraints: "A vector crosses a protocol as `bytes`: little-endian float32, `dim` values"; STO-106 (`get_vectors` returns vectors "as float32"); STO-320 (a second implementation must pass the contract suite) |
| Where | `src/retrellysrag/storage/protocols.py:354-355` (`StoredVector` docstring: "`vector` is as stored"); `protocols.py:480` (`get_vectors` states no dtype) |
| Scenario | With the default `data.vectors.db_dtype = float16` (D-051), `find_vector` returns `StoredVector.vector` as float16 bytes, half the length a caller expects from the stated rule. A caller or another backend (pgvector) that reads it as float32 gets garbage or a length error. The protocol cannot tell the caller the dtype without a separate `SpaceRecord` lookup. The `get_vectors` contract is not written into the protocol, so Task 17 may return stored bytes there too |
| Evidence | The docstring wording against the Global Constraint and STO-106's "as float32" |
| Suggested fix | Either state that `StoredVector.vector` is float32 like every other protocol vector (`copy_vector` re-casts on insert), or make it opaque to callers and add its dtype to the record. Write "float32" into `get_vectors`' docstring |

## R1-F4 The artifact and origin triggers are bypassed by `INSERT OR REPLACE` and fire on unchanged values

| Field | Content |
|---|---|
| ID | R1-F4 |
| Class | note (severity minor; tell Tasks 13 and 15) |
| Status | confirmed (probe 5) |
| Requirement | DAT-146, DAT-165 (`derived_artifacts_fixed`); DAT-038 (`origin_records_keep`); STO-108 (an `artifact_seq` is never given twice) |
| Where | `src/retrellysrag/storage/migrations/corpus/0002_m1.sql:171-184` |
| Scenario | (a) A repository writes the DAT-165 regeneration ("rewrites that row's `text`, `text_sha256`, `generated_at` and `status`") as `INSERT OR REPLACE` or `REPLACE`. SQLite's replace deletes and inserts without firing UPDATE triggers, or DELETE triggers while `recursive_triggers` is off. A changed `artifact_seq`, `kind` or `input_fingerprint` then goes in silently, and the old index id's keyword row and vector are left orphaned. The same form deletes an `origin_records` row past `origin_records_keep`. (b) An `UPDATE ... SET kind = ?, ..., status = ?` that rewrites the whole row, or an upsert `DO UPDATE SET` listing fixed columns with unchanged values, aborts, because `BEFORE UPDATE OF` fires whenever a listed column is in the SET list |
| Evidence | Probe 5: `UPDATE derived_artifacts SET kind = kind, status = 'stale'` raised `IntegrityError`. `INSERT OR REPLACE` of the same `artifact_id` with `artifact_seq` 99, kind `entity` and a new `input_fingerprint` succeeded and left `(99, 'entity', 'f2')` |
| Suggested fix | State in Tasks 13 and 15 that the repositories never use `REPLACE` or upserts on these tables. Optionally add `WHEN NEW.x IS NOT OLD.x` guards so unchanged values pass (amendable until the first release, STO-251) |

## R1-F5 DAT-165 and the trigger freeze `input_fingerprint` for a regenerated artifact whose artifact input changed (spec point)

| Field | Content |
|---|---|
| ID | R1-F5 |
| Class | note (latent until M6; a spec question for the coordinator) |
| Status | unverified (spec reasoning; no M1 artifact kind has artifact inputs) |
| Requirement | DAT-165 ("No other field of an artifact is edited in place"), DAT-145 (a fingerprint mismatch means stale), master section 5 `artifact_id` (kind, sorted input ids, generator fingerprint: no input hashes) |
| Where | `0002_m1.sql:178-184` (`input_fingerprint` in the fixed list) |
| Scenario | A `community_report` A has `member` links to `entity` artifact B. B is regenerated in place under the same id (DAT-165), so its `text_sha256` changes. A's `input_fingerprint` now mismatches, so A goes stale. A's regeneration has the same kind, input ids and generator, so it has the same `artifact_id`. DAT-165 allows only `text`, `text_sha256`, `generated_at` and `status` to change, and the trigger forbids `input_fingerprint`. A therefore stays stale after every regeneration (DAT-145) |
| Evidence | Reading of the three texts. The trigger implements DAT-165 faithfully, but it freezes the rule in a script that becomes immutable at the first release |
| Suggested fix | Before release, ask whether DAT-165's in-place rewrite should also cover `input_fingerprint` and the links' `input_hash`. If so, drop `input_fingerprint` from the trigger's column list |

## R1-F6 Registry in a read-only directory: choice 4's "directory" clause is not implemented

| Field | Content |
|---|---|
| ID | R1-F6 |
| Class | note (severity minor; mostly M0 behaviour) |
| Status | confirmed (probe 6) |
| Requirement | Plan choice 4, `registry.db` row: "One that is not writable (file, directory or file system) opens as it is (M0) ... so queries over existing corpora still run as STO-034 intends"; spec 02 section 14 registry row; STO-034 |
| Where | `src/retrellysrag/storage/registry.py:154` (`_readonly` tests the file only) |
| Scenario | A data home whose directory is read-only while `registry.db` is writable, and no `-wal` or `-shm` is present. `SqliteRegistry.__init__` takes the write path, and `inspect_database` raises the raw `sqlite3.OperationalError: attempt to write a readonly database`. The process cannot start, so no query runs, against STO-034. A version-1 and a version-2 registry fail the same way, so this is pre-existing M0 behaviour that the plan row now claims is handled. The raw error also escapes without a catalogue code |
| Evidence | Probe 6, for both the older and the current registry: `init raised: OperationalError None attempt to write a readonly database`, from `inspect_database` (`sqlite.py:389`) |
| Suggested fix | Make `_readonly` also test `os.access(self.data_home, os.W_OK)`, as `_migrate_before_read` does for a corpus. Translate a read-only error from `inspect_database` to a catalogue code. Add the directory case to `test_readonly_older_registry_answers_m0_reads__STO_034__STO_253` (POSIX branch) |

## R1-F7 Section 18's operation lists differ from the protocols (spec wins unless agreed)

| Field | Content |
|---|---|
| ID | R1-F7 |
| Class | note |
| Status | confirmed (reading) |
| Requirement | Spec 02 section 18: `KeywordIndex` "`add(chunk_seq, fields)`, `remove(chunk_seqs)`, `search(query, filters, weights, limit)`, `trigram_search`, `count`, `rebuild`"; `VectorIndex` "... `rebuild`, `compact` ..."; STO-095 (filters "source, `as_of`, corpus settings") |
| Where | `src/retrellysrag/storage/protocols.py` `KeywordIndex` (no `rebuild`), `VectorIndex` (no `compact`), `KeywordFilters` (no `as_of`) |
| Scenario | Task 5 followed the plan: keyword rebuild is `Maintenance.rebuild_keyword_index` (Task 21) and compaction is `rebuild(compact=True)`. That is sensible, but the plan's preamble says the spec wins where they differ, and nobody has edited the spec (Task 5 deviation 9). A second backend written to section 18 would add a `rebuild` that the default lacks. `KeywordFilters` has no `as_of`, which P4 will need; a field with a default can be added later without breaking callers |
| Evidence | Section 18 table against `protocols.py` |
| Suggested fix | The coordinator agrees deviation 9 and aligns spec 02 section 18's two rows with the protocols (a wording edit), or adds the methods. Note `as_of` for P4 |

## R1-F8 Batch and size keys accept 0

| Field | Content |
|---|---|
| ID | R1-F8 |
| Class | note (for Tasks 17, 18 and 21) |
| Status | unverified (depends on loops not yet written) |
| Requirement | CFG-102; spec 02 section 20; Task 5 deviation 8 |
| Where | `src/retrellysrag/config/keys_m1.py` `_count(...)` with `minimum=0` for `data.keyword.rebuild_batch_ids`, `data.vectors.rebuild_batch_rows`, `search_block_rows`, `sqlite_scan_rows`, `hardware.max_open_vector_files` |
| Scenario | A user sets `data.vectors.rebuild_batch_rows = 0`. It validates. A rebuild loop that reads `LIMIT 0` rows per batch either spins forever under the lease or divides by zero. `max_open_vector_files = 0` may make every search reopen or fail |
| Evidence | Ranges in `keys_m1.py`. No owner bound exists in spec 02 section 20 |
| Suggested fix | Give these keys an owner minimum of 1 in spec 02 section 20 (spec 12 open point 9 allows owner ranges), or have Tasks 18 and 21 clamp and test a value of 0 |

## R1-F9 Frozen records with mapping fields are unhashable

| Field | Content |
|---|---|
| ID | R1-F9 |
| Class | note (for Wave 2 implementers) |
| Status | confirmed (Python semantics: a frozen dataclass hashes every field, and `dict` and `MappingProxyType` are unhashable) |
| Requirement | Plan choice 5 / Task 5 ("maps as `Mapping[str, object]`") |
| Where | `src/retrellysrag/model/data.py`: `SourceVersion.doc_properties` and `scope_hints`, `LedgerEvent.detail`, `ChunkPlacement.native`, `Generator.parameters` (and so `DerivedArtifact` and `DocumentCommit`) |
| Scenario | A repository or Task 20 dedupes records with a `set` or uses one as a dict key. `hash()` raises `TypeError: unhashable type: 'dict'` at runtime, only on records that carry a map |
| Evidence | Language rule; Wave 2 tests that never hash a record will not show it |
| Suggested fix | Say so in Tasks 13 to 15 (key by id, never by record), or set `eq=True, unsafe_hash=False` explicitly and document it |

## What was checked and found sound

- **Corpus tables against spec 02 section 5 and the plan table:** all twelve tables, keys,
  `WITHOUT ROWID` choices, FKs (none from `embeddings` to `chunks`, STO-073), indexes,
  `AUTOINCREMENT` on `embeddings` (STO-120), and `chunk_fts` exactly as section 6. The
  deviation 4 strengthenings change no named column, key or index.
- **Registry script:** `profiles`, `audit_events`, `snapshots`, `released_at`, the five
  `corpora` columns, and `updated_at = registered_at`.
- **Migration rules:** the `-- additive: true` and `-- rebuilds: chunk_fts` headers. A comment
  naming `chunk_fts` forces the header (whole-text search; the test removes the line).
  `min_compatible_version` stays 1. The pending-row statements are in the script's own
  transaction, only for `corpus` and only when `_run_from > 0`, with the progress row deleted
  and the `_new` tables dropped. A new corpus gets `keyword_options` and no pending row.
  `artifact_seq_high` is seeded from `MAX(artifact_seq)`.
- **The no-wait open (R-30):** the mutex is tried without blocking. A `migrate.lock` this process
  already holds is refused without release, and the open releases only the holds it took. The
  version is re-read under both holds. On Windows and macOS, `_thread_lock`'s key and
  `lock_for`'s key agree for an existing lock file (resolve is canonical on Windows; normcase
  is the identity on macOS). Probe 4: eight threads racing the read path on one older corpus
  gave one success and seven `STO_DB_BUSY` with reason `migrating`, no
  `STO_MIGRATION_FAILED`, and version 2 at the end. The existing test's "own hold" case
  fails if `lock.held` is removed from the check.
- **The WAL-aware probe:** it reads the header before it checks the `-wal`. So a checkpoint
  that deletes the WAL in between can only make the probe report a stale, lower version.
  That is a false "pending", which the locked re-check absorbs, never a false "current".
  Header offsets 60 and 68 are correct.
- **Error classes of choice 4:** file or directory not writable gives `STO_SCHEMA_TOO_NEW`. A
  backup permission failure with the source unchanged gives `STO_SCHEMA_TOO_NEW` with one
  warning naming only the error type. Other `RagError` codes are not misread as permission
  errors. `STO_MIGRATION_NO_SPACE` passes through. A held lock gives `STO_DB_BUSY`, retryable,
  with `detail.reason = "migrating"`. No restore memo (SR-12). The registry's writability plays
  no part. Each has a test that fails with the rule broken.
- **`require_version`:** a read-only older registry answers M0 reads, a version-2 repository is
  refused with `STO_SCHEMA_TOO_NEW` (not `STO_REGISTRY_READONLY`), and nothing is written.
- **M1 visible set:** exactly M0's eight plus the six, without `corpus_settings` or the
  `_new` tables. The guard counts FTS5 inserts through `total_changes`, and the test covers
  all six tables.
- **SEC-220:** modes are set with `chmod` after `mkdir` and with `fchmod` after an `O_EXCL`
  create. The umask is never changed and existing paths are untouched. `vectors/` and
  `evals/` are created at `create_corpus` and at a write open only. Logs carry no path or
  text.
- **Task 5 types:** field lists are parsed from spec 01 and spec 02, not copied by hand. The
  literals match the spec enumerations and M0's `CHECK`s. Nullability matches `0001_base.sql`.
  The construction check never prints a value. The protocols carry no NumPy or `sqlite3` type
  (checked by AST and type hints), and the protocol shapes match the plan's Interfaces for
  Tasks 13 to 16.
- **M1 keys:** each matches its spec 12 row (parsed). RDM-101's allowed set is an explicit
  list, and its planted keys are later-milestone keys.
- **05abb93:** the `STO_DB_BUSY` hint and `STO_KEYWORD_REBUILDING` row match spec 02's code
  table, and STO-287's count is 23.

## Audit (coordinator, 2026-12-01)

| Finding | Outcome |
|---|---|
| R1-F1 | Confirmed; the same defect as R2-F1. Fix now by an implementer (fix batch FB-1): the probe opens through STO-341's retry, and the read path catches only `STO_NOT_OUR_DB`; a `STO_DB_BUSY` from the probe is raised, never swallowed. Short re-review after |
| R1-F2 | Confirmed. Fix now in FB-1: `readonly_shm=1` on the report-only probe; the spec 02 section 14 test asserts no file created or changed, and Task 4's relaxed assertion is restored. Windows checked by CI |
| R1-F3 | Confirmed. Fixed by the coordinator: `StoredVector.vector` and `get_vectors` are documented as float32 bytes (STO-106, STO-320). Task 17's contract suite tests it for both `db_dtype` values |
| R1-F4 | Confirmed. Tasks 13 and 15 are told at dispatch: no `INSERT OR REPLACE` or upsert on `derived_artifacts` or `origin_records`, and an UPDATE leaves the fixed columns out. Hardening the triggers (a `BEFORE DELETE` guard) is deferred to the end of the phase |
| R1-F5 | A spec point for M6 (artifacts regenerated in place). Deferred to the end of the phase, to be settled before P7 freezes `0002_m1.sql` |
| R1-F6 | Mostly existing M0 behaviour (a registry in a read-only directory). Deferred to the end of the phase |
| R1-F7 | Agreed as a deviation: `KeywordIndex` rebuilds through Task 21's job and `VectorIndex.compact` is `rebuild(compact=True)`. Spec 02 section 18 is reworded in the end-of-phase spec clarification. The `as_of` filter belongs to the query path (P4), which applies it through `chunk_placements` |
| R1-F8 | Told to Tasks 18 and 21 at dispatch: clamp batch and size keys to at least 1 |
| R1-F9 | Told to the wave 2 implementers at dispatch |
