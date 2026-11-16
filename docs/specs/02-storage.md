# 02 - Storage

| | |
|---|---|
| Status | draft |
| Last changed | 2026-11-16 |
| Implements decisions | D-005, D-016 (storage side), D-017 (storage side), D-025, D-029, D-031, D-038 (data-home layout), D-041 |
| Requirement prefix | `STO` |
| Depends on | `00-master-spec.md`, `01-data-model-and-provenance.md`; interfaces to 03, 04, 07, 08, 09, 13, 14 (section 21) |

## 1. Purpose

Storage decides where every byte lives and how several processes share it safely. It defines the data home, the registry database, one database per corpus, the keyword index, the vector files, the originals store, the job queue and worker lease, migrations, repair primitives and the `Protocol`s callers program against. It is the physical schema for the logical entities of specs 01, 08 and 09. It owns no tool. Research basis: research 04, sections 6, 7, 9, 10.3, 11, 12, 13. Figures marked `[LIT]` were measured on the reference laptop (i7-1065G7, 16 GB, shared with other jobs, synthetic 384-d vectors), so latencies are upper bounds (research 04, section 0).

| ID | Requirement |
|---|---|
| STO-001 | SQLite is the source of truth (MST-019). Every file other than the three databases (vector files, approximate indexes, caches) is rebuildable from them, and deleting one loses no information. The originals store is the one exception: it holds bytes that exist nowhere else (section 10). |
| STO-002 | Storage uses the stdlib `sqlite3`. On open it requires SQLite 3.43 or later (`contentless_delete`, research 04, section 7.1) with FTS5, and `RETURNING` (3.35). Otherwise it raises `STO_SQLITE_UNSUITABLE` naming the version found and the fix (use the uv-managed Python, MST-051). The reference machine had 3.50.4 `[LIT]`. |
| STO-003 | Hashes are SHA-256 lowercase hex (MST-060), including originals and text. |
| STO-004 | No subpackage other than `storage` opens a database, vector file or originals object directly. Callers use the `Protocol`s of section 18 (MST-040, MST-041). |

## 2. Data home

```
<data home>/
├── config.toml                  user configuration (spec 12)
├── registry.db                  section 3
├── models/                      catalog/ (community.toml, user.toml, drafts.toml), weights/<key>/<revision>/, bakeoffs/ (spec 09)
├── logs/queries.db              section 15
├── snapshots/<corpus_uid>/      files owned by spec 13
├── backups/                     registry migration copies (STO-253)
├── tmp/                         scratch; files older than a day are collectable
└── corpora/<corpus_id>/         one directory per corpus:
    ├── corpus.db (+ -wal, -shm)
    ├── worker.lock              lock target, never written to (STO-193)
    ├── vectors/                 <fingerprint>.<generation>.vec ; ann/<fingerprint>.<generation>.usearch
    ├── originals/<aa>/<sha256>  content-addressed objects (section 10)
    ├── figures/<aa>/<sha256>    figure crops (section 10)
    ├── evals/                   evaluation run reports, <run_id>.json and .md (spec 14, EVL-155)
    ├── migrations-backup/       pre-migration copies of corpus.db (STO-253)
    └── tmp/                     partial writes
```

| ID | Requirement |
|---|---|
| STO-010 | Default data home: Windows `%LOCALAPPDATA%\retrellysrag`; macOS `~/Library/Application Support/retrellysrag`; Linux `$XDG_DATA_HOME/retrellysrag`, else `~/.local/share/retrellysrag`. Local, not roaming, so it is not synchronized. Nothing is written outside it except the plugin cache (STO-019) and registered corpus directories (STO-015). |
| STO-011 | Resolution order, first match wins: the `--data-home` argument; the environment variable `RETRELLYSRAG_HOME`; the `data.home` key in the `config.toml` at the default location (a redirect: the default directory then holds only that file); the default. The setup prompt (D-038) writes the redirect through `retrellys setup --data-home` (PLG-051). No tool call writes `data.home` (CFG-203). |
| STO-013 | **Path check** on the data home and every corpus directory at creation, registration and open. A network filesystem (UNC path or remote drive on Windows; `nfs`, `cifs`, `smbfs`, `afpfs`, `sshfs`, `fuse.*`, `9p` per `psutil.disk_partitions`) is refused with `STO_PATH_NETWORK`: WAL needs one host (research 04, section 9.1). A path under a cloud-sync folder (a component named `OneDrive`, `Dropbox`, `Google Drive`, `iCloudDrive`, `Mobile Documents`, `Box`) is refused with `STO_PATH_SYNCED` unless `data.allow_unsafe_paths` is true, because sync clients and scanners hold files open (research 04, section 9.1, unverified). Both are heuristics and the hint says so. |
| STO-014 | On Windows an absolute path is passed with the extended-length prefix (`\\?\`), so a long external corpus path plus `originals/ab/<64 hex>` stays under the limit. Names the plugin creates are lowercase ASCII. |
| STO-015 | A corpus may live at any local path. **Registering** a directory checks it holds a `corpus.db` with our `application_id`, reads `corpus_uid` and `corpus_id` from `corpus_meta`, refuses a `corpus_uid` already registered (`STO_CORPUS_DUPLICATE_UID`) or a `corpus_id` already taken, and adds a registry row with `location_kind = external`. It writes nothing into the directory. Nothing in a corpus directory holds an absolute path, so moving it and registering it again relocates it. |
| STO-016 | The registry row's path is authoritative: renaming a `corpus_id` does not move the directory, and a restore may place the corpus in a new directory named `<corpus_id>.r<n>` under `corpora/` (OPS-161). A directory's name therefore need not equal the `corpus_id`. A registered path that no longer exists sets the corpus `missing` with the notice `STO_CORPUS_PATH_MISSING`; the row is never removed automatically. |
| STO-017 | **Creation:** create the directory and database (with `corpus_meta`), then insert the registry row. **Deletion:** set registry state `deleting`, remove the directory (retrying locked files as STO-116), then delete the row. A directory under `corpora/` with no row is reported `unregistered` (STO-280) and never deleted by that check. |
| STO-019 | The plugin data directory the host provides (D-025) holds caches only: anything there can be deleted and recreated at the cost of download or compute time (tokenizer and grammar prefetch copies, runtime compilation caches, wheel caches). It never holds the registry, a corpus, configuration, weights, catalogs, logs or snapshots. With no such directory the cache is `<data home>/cache/`. |

## 3. Registry database

`registry.db` is one WAL file in the data home shared by every process. It holds what spans corpora or belongs to the user, never corpus content. It is not exported or snapshotted.

| Table | Primary key | Holds | Columns storage defines (owner defines the rest) |
|---|---|---|---|
| `registry_meta` | `key` | Schema version, `min_compatible_version`, `created_at` | Storage |
| `corpora` | `corpus_uid` | One row per corpus | `corpus_id` (unique), `path`, `location_kind` (`home`, `external`), `state` (`active`, `deleting`, `missing`), `created_at`, `registered_at`. Spec 07 adds lifecycle columns by migration |
| `profiles` | `name` | Named subscription profiles (D-024) | `body_json`, `updated_at`. Content: spec 07 |
| `linked_groups`, `linked_group_members` | `group_id`; (`group_id`, `corpus_uid`) | Linked groups (D-032) | `name` (unique), `body_json`; index on `corpus_uid`. Content: spec 07 |
| `link_suggestions` | `pair_key` | Link advisor findings per pair of corpora (spec 07, sections 4 and 12.6) | `state`, `created_at`, `updated_at`, `body_json`. Content: spec 07 |
| `worker_leases` | `corpus_uid` | Election state (section 12) | `holder_id`, `pid`, `host`, `process_started_at`, `holder_kind`, `generation`, `acquired_at`, `heartbeat_at`, `holds_os_lock`, `yield_requested` |
| `rulings`, `ruling_members` | `ruling_id`; (`ruling_id`, `text_sha256`) | User-scope rulings (CFL-134) | As section 5; index on `text_sha256` |
| `conflict_observations`, `pair_verdicts` | `conflict_id`; as section 5 | Observations whose `corpora` list has several corpora; verdicts for cross-corpus pairs | As section 5 |
| `pending_approvals` | `approval_id` (master section 5) | MST-133 | `kind` (`tool_call`, `consent`, `cloud_permission`; OPS-088), `tool`, `parameters_json`, `summary`, `requested_at`, `requested_by`, `state` (`pending`, `approved`, `denied`, `expired`, `done`, `failed`), `decided_at`, `decided_by`, `result_json` |
| `audit_events`, `spend_ledger`, `budgets`, `snapshots` | `event_id`, `entry_id`, `budget_id`, `snapshot_id` | Audit trail, cost ledger, caps, snapshot catalogue (D-040) | Key, `at`, `body_json` only; spec 13 defines the rest. They sit here because they span corpora and must outlive a corpus restore |

| ID | Requirement |
|---|---|
| STO-030 | Every registry write is a short `BEGIN IMMEDIATE` transaction with no computation or I/O inside. Storage checks that an owner's `body_json` is valid JSON; the owning spec's code validates its content. |
| STO-032 | `pending_approvals` changes state only by compare-and-set (`UPDATE ... WHERE approval_id = ? AND state = 'pending'`), so two approvals of one request cannot both succeed. |
| STO-033 | `rediscover_corpora()` re-registers every directory under `corpora/` that holds a valid `corpus.db`, so a lost registry costs profiles, groups and user rulings but not corpora. External paths cannot be found and are listed as lost. |
| STO-034 | With a read-only registry a process still answers queries; it cannot take a lease or write approvals and reports `STO_REGISTRY_READONLY`. |

## 4. Corpus database: connections and transactions

| Setting | Value | Reason |
|---|---|---|
| `journal_mode` | `WAL` (persistent) | Readers and the writer do not block each other (research 04, section 9.1). Three writer and three reader processes ran with zero errors on Windows `[LIT]` (research 04, section 11.1) |
| `synchronous` | `NORMAL` (`data.sqlite.synchronous`) | In WAL a power cut can lose the last commits but not corrupt (research 04, section 9.1). The next sync redoes lost work (ING-030) and jobs resume at their checkpoint |
| `busy_timeout` | 30,000 ms (`data.sqlite.busy_timeout_ms`) | The measured run used 30 s `[LIT]` (research 04, section 9.1) |
| `foreign_keys` | `ON` on every connection | Per-connection and off by default |
| `wal_autocheckpoint`, `journal_size_limit` | 1,000 pages; 64 MiB `[CAL]` | SQLite's default; the limit caps the WAL file left after a checkpoint |
| `cache_size` | 64 MiB per connection `[CAL]` | Keeps `chunks` and the keyword index hot without crowding the vector page cache |
| `auto_vacuum` | `INCREMENTAL`, set at creation | Expiry, removal and collection free pages that `incremental_vacuum` returns to the disk without a full `VACUUM` |
| `application_id` | `0x52545243` corpus, `0x52545247` registry, `0x5254524C` query log | Refuses a foreign file (STO-250) |
| `user_version` | Schema version | Section 14 |
| `query_only` | `ON` on read connections | A reader cannot write by mistake and needs no write lock |
| `secure_delete` | `FAST` on `corpus.db` and `registry.db`; `ON` on `logs/queries.db` | `FAST` zeroes deleted content in pages that are written anyway, at no extra I/O. `ON` also zeroes freed pages, so a query-log purge leaves no query text in the database file. Neither erases file-system blocks (SEC-225) |

| ID | Requirement |
|---|---|
| STO-050 | The settings apply to all three databases unless a row says otherwise, and are set by one function so no connection skips them. |
| STO-051 | **Writes** are `BEGIN IMMEDIATE`, short, one commit. A read transaction is never upgraded to a write (it fails at once with `SQLITE_BUSY_SNAPSHOT`). No write transaction spans a model call, parse, network request or file copy: file work happens first and the transaction records the result. |
| STO-052 | **Reads.** A query reads inside one deferred read transaction, so all its SELECTs see one snapshot, and reads the index epoch in that transaction (STO-152). An ordinary read transaction lasts at most `data.sqlite.read_txn_max_s` (2 s `[CAL]`) so checkpoints can finish (STO-231); repair and copy primitives are exempt. |
| STO-053 | Exactly one process writes content to a corpus: the lease holder (STO-190). Other processes write only work-item leases and acceptances (MOD-020), job enqueue and control (STO-160, STO-164), `corpus_settings` rows with their epoch raise (COR-062), no-wait writes (STO-055) and registry rows. |
| STO-055 | After the timeout a write retries up to 3 `[CAL]` times with a random 50 to 250 ms delay, then raises `STO_DB_BUSY` (retryable). Deleting `-wal` or `-shm` is never a response to BUSY. A **no-wait write** (used by the verification mtime refresh, DAT-215 step 5) sets `busy_timeout` to 0 for its statement and gives up silently on `SQLITE_BUSY`. |
| STO-056 | Every write transaction first checks `user_version` equals the schema the code expects, else raises `STO_SCHEMA_TOO_NEW` (STO-252). |
| STO-060 | Change propagation (spec 01 section 9, steps 1 to 10) and the document commit of ING-003 are each one transaction: base rows, keyword rows, `indexed` flags, embedding orphan marks, artifact status, ledger event and epoch increase commit together or not at all. |
| STO-061 | A vector file is touched only after the transaction that changed `embeddings` has committed (section 8). Files outside the database (originals, crops) are written before the transaction that references them and removed after the one that stops referencing them. A crash leaves at worst an unreferenced file, which collection removes (STO-282). |

## 5. Corpus database: table catalogue

Conventions. `chunk_seq` is an `INTEGER PRIMARY KEY AUTOINCREMENT` on `chunks`, never reused, and is the foreign key to chunks in every table of this database; `chunk_id` appears only in `chunks` and in the polymorphic `input_id` of `derivation_links`. `body_json` holds an owner-defined JSON object. "Logical" cites where fields are defined; only physical additions are listed. Foreign keys (FK) are enforced (STO-050).

| Table | Primary key | Logical fields | Physical additions | Indexes |
|---|---|---|---|---|
| `corpus_meta` | `key` | Master 5, 7, 9.4 | Rows: `schema_version`, `min_compatible_version`, `corpus_uid`, `corpus_id`, `created_at`, `sizing_tokenizer` (name, file sha256; MST-127), `embed_assignment` (json), `embed_fingerprint` (MOD-240) | none |
| `index_epoch` | `id` (check `id = 1`) | MST-123 | `epoch` (starts at 1), `changed_at`, `last_reason`, `graph_generation` (starts at 0, STO-154) | none |
| `corpus_settings` | `key` | Specs 07, 12 | `value_json`, `updated_at`. The corpus configuration layer: tier, switches, `store_originals`, `history_searchable`, source roots | none |
| `sources` | `source_id` | Spec 01 2.1 | `removed_by_user` (ING-044) | unique `canonical_uri`; `status` |
| `source_versions` | `source_version_id` | Spec 01 2.1 (incl. `processing_fingerprint`, `parse_status`, `searchable`, `original_state`, `secret_scan_mode`, `secret_rules_version`) | `ingest_state` (ING-002: `acquired`, `processed`, `indexed`, `recorded`, `failed`; `discovered` lives only in checkpoints); `parse_status` also allows `no_text` (ING-153). FK `source_id` | (`source_id`, `status`); `content_sha256`; (`status`, `superseded_at`); `processing_fingerprint` where `status = 'current'` |
| `extracted_texts` | `source_version_id` | Spec 01 2.2 | `text_z` (BLOB), `compression` (`zlib`) | none |
| `originals` | `content_sha256` | Spec 01 2.2 | `has_secret`; `ref_count` is computed, not stored (STO-072) | none |
| `secret_findings` | (`source_version_id`, `char_start`) | Spec 01 2.2, DAT-060 | none. FK `source_version_id`, deleted with the version's extracted text | `rule_id` |
| `ledger_events` | `event_id` (UUIDv7) | Spec 01 2.2 | `detail_json`. Triggers abort any `UPDATE` or `DELETE` (STO-071) | (`source_id`, `event_id`); `kind` |
| `origin_records` | `origin_id` | Spec 01 section 4 | none | `source_version_id`; `source_id` |
| `date_candidates` | `candidate_id` | Spec 01 section 3 | none | `source_version_id` |
| `chunks` | `chunk_seq` | Spec 01 2.3 | Unique `chunk_id`; `heading_path` and `native` as JSON text; `index_header` (ING-252); `indexed` (DAT-012); `token_count` (sizing tokenizer) | unique `chunk_id`; `source_id`; `text_sha256`; (`indexed`, `chunk_seq`) |
| `chunk_placements` | (`source_version_id`, `ordinal`), without rowid | Spec 01 2.3 | `chunk_seq`, `parent_seq`, `prev_seq`, `next_seq` replace the chunk id fields. FK to `source_versions`, `chunks` | unique (`chunk_seq`, `source_version_id`); `table_id` where not null |
| `chunk_regions` | (`source_version_id`, `ordinal`, `region_no`), without rowid | Spec 01 2.3 | `region_no`. FK to `chunk_placements` | none |
| `tables` | (`source_version_id`, `table_id`) | ING-140 | `n_rows`, `n_cols`, `page`, box `x0` to `y1`, `coord_origin`, `unit`, `caption`; meaning: spec 03 | none |
| `table_cells` | (`source_version_id`, `table_id`, `row_idx`, `col_idx`), without rowid | ING-140 | `row_span`, `col_span`, `text`, `header_kind` (`none`, `column`, `row`), `page`, box. FK to `tables` | none |
| `figures` | (`source_version_id`, `figure_id`) | ING-150 | `page`, box, `coord_origin`, `unit`, `caption`, `chunk_seq` (the figure chunk), `crop_sha256`, `crop_bytes`, `crop_format` | `crop_sha256` |
| `derived_artifacts` | `artifact_id` | Spec 01 8.1 | `artifact_seq` (unique integer, never reused; STO-108). Generator record flattened: `generator_kind`, `provider`, `model`, `model_version`, `prompt_sha256`, `parameters_json`, `code_version`, `generator_fingerprint` | (`kind`, `status`); `input_fingerprint` |
| `derivation_links` | (`artifact_id`, `input_kind`, `input_id`, `role`), without rowid | Spec 01 8.1 | FK to `derived_artifacts` | (`input_kind`, `input_id`) for DAT-143 |
| `graph_nodes` | `node_id` INTEGER | Spec 04 | `node_kind`, `ref` (an `entity_id`, a `chunk_seq` or a community key; spec 04, section 8.1), `body_json` | (`node_kind`, `ref`) |
| `graph_edges` | `edge_id` INTEGER | Spec 04 | `src`, `dst`, `edge_kind`, `weight`, `chunk_seq` (null), `artifact_id` (null) | (`src`, `edge_kind`); (`dst`, `edge_kind`); `chunk_seq` |
| `chunk_fts`, `chunk_trgm` | rowid = `chunk_seq` | Section 6 | FTS5 virtual tables (the second optional) | n/a |
| `embedding_spaces` | `model_fingerprint` | MOD-240, MOD-152 | `state` (`building`, `active`, `retired`), `dim`, `db_dtype`, `fingerprint_json`, `file_name`, `file_generation`, `created_at`, `retired_at` | none |
| `embeddings` | `embedding_id` INTEGER | MOD-154 | `model_fingerprint`, `chunk_seq`, `vector` (BLOB), `index_text_sha256`, `truncated`, `embedded_at`, `orphaned_at` (null while the chunk is indexed) | unique (`model_fingerprint`, `chunk_seq`); (`model_fingerprint`, `index_text_sha256`); `orphaned_at` where not null |
| `ann_indexes` | (`model_fingerprint`, `generation`) | Section 9 | `file_name`, `rows`, `high_water_embedding_id`, `params_json`, `recall_at_10`, `state`, `built_at` | none |
| `jobs` | `job_id` | MST-090, MST-091 | Section 12 | (`state`, `priority`, `created_at`); `kind` |
| `job_checkpoints` | (`job_id`, `unit_key`), without rowid | MST-092 | `done_at`, `detail_json`. FK to `jobs` | none |
| `run_reports` | `job_id` | MST-093 | `report_json`, `created_at`. FK to `jobs` | none |
| `dead_letters` | `dead_letter_id` INTEGER | MST-042, ING-292, MOD-023 | `kind` (`document`, `work_item`, `artifact`), `subject`, `source_id`, `source_version_id`, `step`, `error_code`, `message`, `attempts`, `job_id`, `first_seen_at`, `last_seen_at`, `state` (`open`, `resolved`, `dismissed`) | unique (`kind`, `subject`, `step`); (`state`, `job_id`) |
| `work_items` | `item_id` | MOD-020, spec 09 4.1 | `job_id`, `role`, `state`, `attempt`, `lease_expiries`, `batch_id`, `lease_token`, `lease_expires_at`, `created_at`, `updated_at`, `payload_json` (inputs, instructions, schema, limits), `result_json`, `rejection_json`. FK to `jobs` | (`state`, `created_at`); `job_id`; `batch_id` |
| `conflict_observations` | `conflict_id` | CFL 12.2 | `state`, `first_seen`, `last_seen`, `seen_count`, `body_json` | `state`; `last_seen` |
| `rulings`, `ruling_members` | `ruling_id`; (`ruling_id`, `text_sha256`), without rowid | CFL 12.4 | `conflict_id`, `state`, `created_at`, `body_json` (all 12.4 fields); members for lookup by hash | `conflict_id`; `state`; `text_sha256` |
| `pair_verdicts` | (`hash_a`, `hash_b`, `detector`, `model_fingerprint`, `level`), without rowid | CFL 12.5 | `hash_a` < `hash_b`; `label`, `probabilities_json`, `rule_hits_json`, `judge_type`, `scored_at` | `scored_at` |
| `result_cache` | `cache_key` (hex) | Spec 05, QRY-180 | `home_epoch`, `epochs_json`, `created_at`, `last_used_at`, `value_z`. Written by no-wait writes from any process (STO-055). Holds identifiers, scores and answer text, never query text | `last_used_at` |
| `llm_cache` | `cache_key` (hex) | Spec 04, TIR-276 | `kind`, `model_fingerprint`, `value_json`, `created_at`, `last_used_at` | `last_used_at` |
| `llm_cache_inputs` | (`cache_key`, `text_sha256`), without rowid | Spec 04, TIR-276 | The text hash of each chunk an entry was computed from. FK to `llm_cache`, deleting with it | `text_sha256` |
| `golden_queries` | `golden_id` | Spec 14 5.1 | `status`, `answerable`, `review`, `created_at`, `body_json` (the other 5.1 fields) | `status` |
| `golden_entries` | (`golden_id`, `entry_no`), without rowid | Spec 14 5.1 (`gold`), 5.4 | `source_id`, `content_sha256`, `span_start`, `span_end`, `grade`, `state`, `body_json`. FK to `golden_queries` | `source_id` |
| `eval_records` | `record_id` INTEGER | Spec 14 section 7.2; spec 06 | `kind` (named by the spec that writes the record: spec 14's signal validations, spec 06's `esc_*` state, probe, decision, recommendation, pilot and analysis records), `subject`, `created_at`, `stale`, `body_json` | (`kind`, `subject`, `created_at`) |
| `schema_migrations` | `version` | Section 14 | `name`, `script_sha256`, `applied_at`, `app_version` | none |

| ID | Requirement |
|---|---|
| STO-071 | `ledger_events` rejects updates and deletes by trigger (DAT-073). Rows leave only when the corpus is deleted. |
| STO-072 | Spec 01's `ref_count` of an original is computed as the count of `source_versions` with `original_state = 'stored'` and that `content_sha256`, so it cannot drift. |
| STO-073 | `embeddings` has no foreign key to `chunks`, because an `orphaned_at` row outlives its chunk (STO-103). Since `chunk_seq` is never reused, an orphan cannot be mistaken for another chunk. |
| STO-075 | Extracted text is zlib-compressed (`data.text.compression_level`, 6 `[CAL]`) and held in SQLite, not in files: citations, verification and `open_source` read it in the same snapshot as the chunks (DAT-075), and it survives an originals purge. A test checks DAT-010 for every placement through it. |
| STO-076 | `conflict_observations`, `rulings`, `ruling_members` and `pair_verdicts` hold hashes, addresses and states, never query text (CFL 12.2). They are excluded from export and snapshots by default (spec 13 may include rulings). `pair_verdicts` entries may be deleted at any time; nothing depends on them. |

## 6. Keyword index

`chunk_fts` is an FTS5 table, created at M1 when `index.lexical` is on.

```
CREATE VIRTUAL TABLE chunk_fts USING fts5(
  heading, header, prefix, body, ident,
  content = '', contentless_delete = 1,
  tokenize = "unicode61 tokenchars '_'", detail = full);
```

| Column | Content (MST-064 index text) |
|---|---|
| `heading` | The heading path joined with ` > ` |
| `header` | `index_header` (repeated table header, or code signature) |
| `prefix` | The valid `context_prefix` artifact grounded in the chunk (T3), else empty |
| `body` | `chunk.text` |
| `ident` | Lowercase sub-tokens of identifiers found in the other columns (STO-092) |

Five columns give spec 04 per-field weights through `bm25(chunk_fts, w1, ..., w5)` (D-022); the weights are spec 04's. The table is contentless: it holds tokens, not a second copy of the text, and no `snippet()` or `highlight()` is used (snippets are cut from `chunks.text`).

| ID | Requirement |
|---|---|
| STO-090 | The tokenizer is `unicode61` with `_` as a token character, so `snake_case` stays one token and matches exactly; other `unicode61` options keep their defaults. `detail = full` keeps phrase queries possible. |
| STO-091 | `ident` is filled by default (`data.keyword.split_identifiers`). Measured on 37,424 code chunks (research 04, section 7.2) `[LIT]`: unicode61 with `tokenchars '_'` took 63 MB and 3.2 s, answering `json_decoder` in 0.02 ms and the sub-token `decoder` in 0.12 ms; adding the pre-split column raised it to 78 MB, 3.3 s plus 22.8 s of Python splitting, with `decoder` at 0.41 ms and `json decoder` at 0.12 ms. FTS5 cannot split camelCase itself. The finding that original identifiers stay in the main column and the split column is weighted lower (research used 0.5 against 1.0) is `[LIT]`. |
| STO-092 | **Splitting.** Match `[A-Za-z_][A-Za-z0-9_]*` in `heading`, `header`, `prefix` and `body`. Split each match on underscores and at camelCase boundaries (lower-to-upper, letter-to-digit, acronym-to-word: `HTTPServer` gives `HTTP`, `Server`). Lowercase, drop one-character pieces, drop an identifier whose only piece is itself, and write the distinct remaining pieces space-separated into `ident`. |
| STO-093 | **Rows in the ingestion transaction.** A chunk that becomes `indexed` gets one row with `rowid = chunk_seq`. A chunk that stops being `indexed` is removed with `DELETE FROM chunk_fts WHERE rowid = ?`. A changed prefix replaces the row (delete, insert) in the transaction that makes the artifact valid. A keyword row exists if and only if the chunk is `indexed` and `index.lexical` is on. |
| STO-094 | The optional trigram table `chunk_trgm` (`data.keyword.trigram`, default false; one column `body`, `detail = none`) serves substring and `LIKE '%JSONDecodeError%'` lookups and is written and deleted like `chunk_fts`. Measured `[LIT]`: 146 MB and 13.3 s, 70 MB with `detail = none`; `LIKE` 0.20 ms, `decoder` 2.6 ms. |
| STO-095 | Keyword search returns `chunk_seq` and `bm25` rank; storage maps `chunk_seq` to `chunk_id` and applies SQL filters (source, `as_of`, corpus settings) through `chunks` and `chunk_placements`. Only `chunk_fts` is recreated by `rebuild_keyword_index` (STO-283); a schema change to it is a migration that rebuilds. |
| STO-096 | **Derived artifacts in the keyword index.** An artifact of a kind spec 04 names as indexable (TIR-029, TIR-220, 9.5) has one `chunk_fts` row while its status is `valid`, under its index id (STO-108): `heading` and `body` as spec 04 builds them, the other columns empty. The row is written in the transaction that makes the artifact `valid` and deleted in the one that makes it `stale` or `tombstoned` (spec 01, section 9, steps 5 to 7). |

## 7. Embeddings in SQLite

| ID | Requirement |
|---|---|
| STO-100 | Vectors are stored in `embeddings.vector` as little-endian values of `embedding_spaces.db_dtype`, `float16` by default (`data.vectors.db_dtype`, or `float32`), L2-normalized before storage whatever the catalog's `normalize` field says, so the score is always cosine similarity (spec 09, section 8). Half precision halves SQLite size and is converted once when a file is built, so a vector file always equals `float32(stored value)` and a rebuild reproduces it exactly (STO-113). |
| STO-101 | An `embedding_spaces` row exists per model fingerprint (MOD-240), with `state` `building` (a second file built beside the current one, MOD-152 step 3), `active` (the corpus's `embed` assignment, MST-076) or `retired` (MOD-152 step 6). Exactly one space is `active` when `index.dense` is on and an embedder is assigned. |
| STO-102 | **Index-text hash.** Each `embeddings` row records `index_text_sha256`, the SHA-256 of the index text embedded (MST-064). `find_vector(fingerprint, index_text_sha256)` returns a row from the corpus with that pair, including an orphan. `copy_vector(row, chunk_seq)` inserts a row for another chunk with the same vector and hash in the caller's transaction. A moved or renamed file, whose chunks get new `chunk_id`s (ING-040), reuses vectors instead of embedding again. |
| STO-103 | **Orphaning.** When a chunk stops being `indexed`, the same transaction sets `orphaned_at` on its `embeddings` rows (all spaces) rather than deleting them, and the file row is tombstoned afterwards (STO-115). `collect_orphans` deletes an orphan older than `data.vectors.reuse_grace_hours` (24 `[CAL]`; 0 deletes at once and disables reuse). An orphan is no index entry for DAT-170: no search reads it and the audit ignores rows with `orphaned_at` set. |
| STO-104 | All writes to `embeddings` and `embedding_spaces` come from the lease holder. The embed job writes one transaction per embedded batch (batch size: spec 04), which raises the epoch (MST-123). Rebuilds read in batches of `data.vectors.rebuild_batch_rows` (50,000 `[CAL]`). |
| STO-105 | `truncated` is set on a row embedded from the first `max_input_tokens` tokens only (MOD-154). `coverage(fingerprint)` returns: indexed chunks; chunks with a non-orphan row; rows and live rows in the file; delta rows (STO-120); truncated rows; share embedded. `corpus_info` and `status` show it (ING-253). Chunks wanting a vector are those `indexed` with no non-orphan row for the fingerprint, found by index with no read of `vector`. |
| STO-106 | `get_vectors(fingerprint, index_ids)` returns the stored non-orphan vectors of the named space as float32, read from `embeddings` by index. Spec 08 uses it for the cosine test between evidence pairs (CFL section 4.2). A missing vector is reported as missing, never computed. |
| STO-107 | Deleting an `embedding_spaces` row (a retired space removed on request, spec 13) deletes its `embeddings` rows in batches, its file generations, and its `ann_indexes` rows and files. The `active` space cannot be deleted. |
| STO-108 | **Index ids.** Keyword rows, `embeddings` rows, vector-file ids, `allowed` sets and search results are keyed by an index id, a signed 64-bit integer. A chunk's index id is its `chunk_seq`. An indexable artifact's index id is `2^62 + artifact_seq`. Wherever sections 6 to 9 say `chunk_seq` for one of these, an artifact's index id is equally valid; -1 stays the tombstone. `CorpusStore` resolves an index id to a `chunk_id` or an `artifact_id`. An artifact's vector follows the rules of a chunk's: embedded by the embed job, orphaned when the artifact stops being `valid`, reusable by index-text hash. The STO-105 coverage counts chunks and indexable artifacts separately. |
| STO-109 | `add` for an index id that already has a non-orphan row in the space replaces it: the old row is deleted in the same transaction and its file row tombstoned afterwards (STO-115). Until that transaction the old vector keeps serving, so a chunk whose index text changed stays findable (TIR-063). |

## 8. Vector files

One file holds one embedding space in one generation: `vectors/<fingerprint>.<generation>.vec`. It is read through a read-only `numpy.memmap`, so all processes share the same pages through the operating system cache. It is derived: SQLite holds the same vectors.

**Layout.** Little-endian. The header is 4,096 bytes; rows start at byte 4,096.

| Offset | Size | Field | Meaning |
|---|---|---|---|
| 0 | 8 | `magic` | ASCII `RTRVEC01` |
| 8 | 4 | `format_version` | 1 |
| 12 | 4 | `header_bytes` | 4096 |
| 16 | 4 | `dim` | Dimensions |
| 20 | 4 | `dtype` | 1 = float32 (the only value in version 1) |
| 24 | 8 | `capacity_rows` | Rows allocated; fixed within a generation |
| 32 | 8 | `generation` | Matches the file name and `embedding_spaces.file_generation` |
| 40 | 8 | `ids_offset` | `4096 + capacity_rows * dim * 4`, rounded up to a multiple of 4096 |
| 48 | 16 | `corpus_uid` | UUID bytes |
| 64 | 8 | `fingerprint` | The 16 hex digits of the model fingerprint as 8 bytes |
| 72 | 4 | `flags` | Bit 0: vectors are L2-normalized (always set) |
| 76 | 4 | `static_crc32` | CRC-32 of bytes 0 to 75 |
| 128 | 8 | `row_count` | Rows published, tombstoned included |
| 136 | 8 | `live_count` | Rows whose id is not -1 |
| 144 | 8 | `high_water` | Highest `embedding_id` held in the file |
| 152 | 8 | `epoch` | Index epoch when the counters were last written |

The vector array is `row_count` rows of `dim` float32, row `i` at `4096 + i * dim * 4`. The id array holds `capacity_rows` signed 64-bit integers at `ids_offset`; entry `i` is the `chunk_seq` of row `i`, or -1 for a tombstone. File length is `ids_offset + capacity_rows * 8`. The map from row to `chunk_id` is `chunk_seq` through `chunks`.

| ID | Requirement |
|---|---|
| STO-110 | A reader maps the file read-only, checks `magic`, `format_version`, `static_crc32`, `corpus_uid` and `fingerprint` against SQLite, and uses only `row_count` rows. A mismatch is `STO_VECTOR_FILE_INVALID`: search falls back to STO-125 and a rebuild is queued. |
| STO-111 | **Append** (lease holder only), after the `embeddings` transaction commits: write the new rows, then their ids, then one 32-byte write of `row_count`, `live_count`, `high_water` and `epoch` at offset 128. Counters are published last, so a reader never uses an unwritten row. Writes use ordinary file I/O, not the mapping. Whether the counter write is atomic to a mapped reader is checked in M1 (open point 6); STO-117 makes a wrong read harmless. |
| STO-112 | **Capacity.** A new generation has `capacity_rows = ceil((live rows + rows pending embedding) * (1 + data.vectors.headroom_pct / 100))`, at least 4,096; `headroom_pct` is 10 `[CAL]`. Pending rows are known from STO-105 when a job starts, so a bulk ingest allocates once. A file is never grown in place: truncating or extending a file other processes have mapped fails on Windows (research 04, section 11.4). When an append would exceed capacity the holder builds the next generation (STO-113). |
| STO-113 | **Rebuild from SQLite** `rebuild_vector_file(fingerprint)`: (1) allocate `<fp>.<g+1>.vec.tmp` in `vectors/` at the STO-112 capacity; (2) read non-orphan `embeddings` rows of the fingerprint by `embedding_id` in batches, convert to float32, write rows and ids; (3) write the header, flush, fsync; (4) rename to `<fp>.<g+1>.vec`; (5) in one transaction set `file_name` and `file_generation` and raise the epoch. The old generation is untouched. A crash before step 5 leaves a file collection removes. |
| STO-114 | **Compaction** is a rebuild that copies live rows only. It runs when tombstones exceed `data.vectors.compact_tombstone_pct` (20 `[CAL]`) of `row_count`, when capacity is exhausted, and on request (spec 01 open point 2). |
| STO-115 | **Deletion.** `tombstone(chunk_seqs)` (lease holder, after the commit that unindexed them) matches them against the id array and writes -1, then lowers `live_count`. After a crash, stale ids are tombstoned at the next lease start by comparing the id array with the non-orphan `embeddings` rows of the space. |
| STO-116 | **Replacing a file under mappers.** A file is never overwritten, truncated or deleted while current; a new generation is a new name. Each search reads `embedding_spaces.file_generation` in its snapshot and, if it differs from the mapped file, maps the new one and closes the old. Old generations are deleted by any process that finds one that is not the current generation of a non-retired space (STO-282). On POSIX the unlink succeeds and mappers keep their pages. On Windows it fails with a sharing error while any process maps the file; it is retried at each collection and never forced, and a leftover file costs only disk. This also avoids the crash seen adding to a mapped usearch index `[LIT]` (research 04, section 12.5, risk 7). |
| STO-117 | A reader never trusts the file alone: every candidate is confirmed by a non-orphan `embeddings` row for the same `chunk_seq` and fingerprint, and dropped otherwise. Search is therefore correct while the file lags (rows tombstoned late, a crash before the append) or, after a power cut under `synchronous = NORMAL`, runs ahead of SQLite. |
| STO-118 | A retired space's file is read-only: no appends or tombstones. After a rollback an embed job completes its coverage (MOD-152 step 6). Vectors of two models are never in one file or one scored set (MST-121, MOD-155). |

**Exact search.** `search_dense(fingerprint, query_vector, k, allowed)`; `allowed` is an optional set of `chunk_seq` from SQL filters.

1. In the caller's read transaction read the space row and epoch; map or reuse the generation file (STO-116). With no usable file, go to step 6 over SQLite rows (STO-125).
2. L2-normalize the query as float32 (a query over the input limit was already truncated, MOD-154).
3. For blocks of `data.vectors.search_block_rows` rows (65,536 `[CAL]`) up to `row_count`: score with a matrix-vector product (BLAS, `hardware.search_threads`), set to minus infinity rows whose id is -1 or not in `allowed` (`numpy.isin`), and merge the block's best into a running top `k' = 2k + 10`.
4. Score the delta (STO-120) the same way.
5. Confirm candidates against SQLite (STO-117). If fewer than `k` survive and rows were left out, repeat step 3 with `k'` doubled, up to 3 `[CAL]` times.
6. Return `(chunk_seq, score)` for the top `k`, descending.

| ID | Requirement |
|---|---|
| STO-120 | The **delta** is every non-orphan `embeddings` row of the fingerprint with `embedding_id` above the header's `high_water`, read from SQLite by index range. If it exceeds `data.vectors.delta_max_rows` (50,000 `[CAL]`) search still runs, adds the notice `STO_VECTOR_DELTA_LARGE` and asks the worker for a sync. |
| STO-121 | Exact search returns the true top `k` by cosine over all non-orphan stored vectors, so recall is 1.0 by construction `[LIT]` (research 04, section 6.2). A test compares it with a brute-force scan on random data with and without `allowed`, across an append, a tombstone and a generation swap. |
| STO-122 | Latency and memory: one query over 1,000,000 float32 vectors of 384 dimensions from a warm mapped file took 81 ms median (73 ms best) with a 1.5 GB file shared through the page cache; cost grows about linearly with rows and dimensions, about 4 GB at 1M x 1024 `[LIT]` (research 04, section 6.2). The matrix is never kept as float16 or int8 and converted per query: that measured 2.8 s and 1.1 s `[LIT]`. |
| STO-123 | A process keeps at most `hardware.max_open_vector_files` (16 `[CAL]`) files mapped and unmaps the least recently used. Each hot corpus costs `rows * dim * 4` bytes of page cache. |
| STO-124 | `activate_space(fingerprint)` (spec 09 calls it after the check and approval, MOD-158) fails with `STO_SPACE_INCOMPLETE` unless every `indexed` chunk has a non-orphan row (embedded or `truncated`). Otherwise one transaction sets it `active`, the previous space `retired`, `corpus_meta.embed_fingerprint` and `embed_assignment`, and raises the epoch. Rollback is the same call on the retired space and rebuilds nothing. `build_beside` creates the `building` row and file; `abort_build` (MOD-156) deletes them. |
| STO-125 | With no usable file (not yet built, invalid, or fewer than `data.vectors.sqlite_scan_rows`, 20,000 `[CAL]`, rows) search scores the SQLite rows directly in batches, so small corpora need no file. |

## 9. Optional approximate index

An accelerator for corpora where exact search is too slow or the matrix will not fit the page cache. It is never required and never the only copy of anything (D-031). Built at M7.

| ID | Requirement |
|---|---|
| STO-130 | It is **offered** (a notice, never built unasked) when `live_rows * dim * 4` exceeds `data.ann.offer_bytes` (6 GiB `[CAL]`, about 1.5M vectors at 1024 dimensions) or the 95th percentile of exact search over the last 100 queries exceeds `data.ann.offer_p95_ms` (300 `[CAL]`). At 1M x 384 exact search takes 81 ms `[LIT]`, so it is not offered there. The build is a `cpu-heavy` job with an estimate; the reference measurement is 466 s for 1M vectors, with recall 0.69 at first settings `[LIT]` (research 04, section 6.2). |
| STO-131 | It is built from the `embeddings` rows (not the file) with usearch (Apache-2.0, optional extra `[ann]`) as an HNSW index written to `vectors/ann/<fp>.<generation>.usearch.tmp`, renamed, and registered in `ann_indexes` in one transaction. It is opened as a memory map and never added to. |
| STO-132 | **Recall check.** After the build, `data.ann.recall_samples` (200 `[CAL]`) stored vectors are queried; the approximate top 10 is compared with the exact top 10 and the mean overlap is stored as `recall_at_10`. The index is used only at `data.ann.min_recall` (0.95 `[CAL]`) or better; otherwise its state is `rejected` and the user is told the figure. |
| STO-133 | A search using it also scores the delta exactly (STO-120) and confirms candidates against SQLite (STO-117). When `allowed` keeps fewer than 5% `[CAL]` of rows it uses exact search instead. The index is rebuilt, never edited, when more than 20% `[CAL]` of its rows are stale or tombstoned. Deleting the file and its row at any time changes only speed. |

## 10. Originals, figure crops and other files

| ID | Requirement |
|---|---|
| STO-140 | **Originals store.** Object path `originals/<first two hex>/<content_sha256>`, no extension; this relative path is `storage_ref` (spec 01 open point 2). `put(stream)` writes to `tmp/` while hashing, then `os.replace`s into place; an existing object is kept and the copy dropped (DAT-051). A Windows sharing error from a scanner or indexer is retried up to 5 times `[CAL]` with 50 to 200 ms delays. The object is the raw bytes (DAT-059); the `originals` row and `original_state = 'stored'` are written in the document transaction after the object exists (STO-061). |
| STO-142 | **Secret flag.** `originals.has_secret` is the OR of `original_has_secret` over the versions using the object (MST-125). `list_originals(exclude_secret)` lets spec 13 and 15 leave flagged objects out of an export without reading them. |
| STO-143 | **Purge** `purge_originals(content_hashes)` (called by spec 13) deletes the object files, then in one transaction deletes their `originals` rows, sets `original_state = 'purged'`, writes `original_purged` events with `bytes_freed`, and removes empty fan-out directories; a file that fails to delete keeps its row. It never touches `origin_records`, `extracted_texts`, `chunks` or figure crops (DAT-055, DAT-038). |
| STO-145 | **Figure crops** are files `figures/<first two hex>/<crop_sha256>`, identical crops stored once. A crop is data, not a derivation: it survives an originals purge. A file is removed when no `figures` row references it. Crops stay out of `corpus.db` so the database holds no binary media. |

## 11. Index epoch

| ID | Requirement |
|---|---|
| STO-150 | The epoch is `index_epoch.epoch`, 1 at creation, and only increases. Restore and import set it above any value the corpus held on this machine (spec 13 passes the old value). |
| STO-151 | **Raising.** `bump_epoch(reason)` runs `UPDATE index_epoch SET epoch = epoch + 1, changed_at = ?, last_reason = ?` inside the same write transaction as the change it reports, so neither can commit without the other. It is raised by: a committed document (ING-297), propagation, an embedding batch (STO-104), a generation swap or space activation, an index built or dropped, and a `corpus_settings` write the caller flags as affecting queries (specs 07 and 12 classify keys). |
| STO-152 | A reader reads the epoch inside its query's read transaction (STO-052). The epoch in the evidence package (MST-088) is that of the snapshot the results came from. |
| STO-153 | **Noticing.** A process keeps the epoch of its last query per corpus. At the next query, if the epoch differs, it drops what it derived from the old state: result-cache entries, a mapped vector generation if the generation changed, prepared plans, and what spec 04 lists (TIR-275). Anything derived from the graph is dropped only when the graph generation also changed (STO-154). The check is one primary-key lookup; no process polls. |
| STO-155 | **Relocation.** When a corpus's registry `path` changes while processes have it open (a restore that swaps directories, OPS-162; `set_corpus_path`), the operation's last write to the old database raises its epoch with `last_reason = 'relocated'`. A process that sees that reason re-reads the registry row, closes its connections and mapped files, and opens the corpus at the new path. A query in flight finishes on the old files. |
| STO-154 | **Graph generation.** `index_epoch.graph_generation` increases by one in every transaction that changes `graph_nodes` or `graph_edges`, together with the epoch. It lets a process keep its graph projection across epoch changes that did not touch the graph, such as each batch of an embedding backfill. It is read in the same lookup as the epoch. |

## 12. Jobs and the worker lease

**Job tables.** `jobs` holds the MST-090 fields: `job_id`, `kind`, `cost_class`, `state` (MST-091), `parameters_json`, `estimate_json`, `progress_json`, `result_json`, `dead_letter_count`, `created_at`, `started_at`, `finished_at`; and physical `priority` (higher first, default 0), `not_before`, `parent_job_id`, `requested_by`, `control` (`none`, `pause`, `cancel`), `pause_reason` (`deferred` for ING-290, `consent`, `access` for COR-302, `budget` for OPS-060), `lease_holder`, `lease_generation` (set while `running`), `attempts`, `error_code`, `error_message`.

| ID | Requirement |
|---|---|
| STO-160 | `enqueue(kind, parameters, cost_class, priority, estimate, not_before)` may be called by any process, is one short transaction and returns `job_id` at once (MST-035). A job whose cost class needs consent is enqueued `paused` with `pause_reason = 'consent'` and runs only after `resume`. |
| STO-161 | **Claim** (lease holder, in `BEGIN IMMEDIATE`): `UPDATE jobs SET state='running', lease_holder=:me, lease_generation=:gen, started_at=COALESCE(started_at,:now), attempts=attempts+1 WHERE job_id=(SELECT job_id FROM jobs WHERE state='queued' AND (not_before IS NULL OR not_before<=:now) ORDER BY priority DESC, created_at LIMIT 1) RETURNING *`. At most `data.worker.max_running_jobs` (1 `[CAL]`) jobs of one corpus run at once. |
| STO-162 | **Checkpoint** (MST-092), one transaction per unit of work. First `UPDATE jobs SET progress_json=? WHERE job_id=? AND state='running' AND lease_generation=?`; zero rows rolls back and raises `LeaseLost`. Then the unit's data, its `job_checkpoints` row (`unit_key`, such as a `source_version_id` or batch number) and the epoch raise. Units are idempotent by key, so a repeated unit changes nothing. Killing a job loses at most the unit in progress. On resume the runner skips completed `unit_key`s; checkpoints are deleted when a job `succeeds` and kept otherwise. |
| STO-164 | **Pause and cancel.** Any process may set `control` (`UPDATE ... WHERE state IN ('queued','running')`). A `queued` job becomes `paused` or `cancelled` at once. The runner reads `control` at each checkpoint, finishes the unit, commits, and sets the state. Resuming sets `queued`. A job in `succeeded`, `failed` or `cancelled` never changes state again. |
| STO-165 | **Preemption.** At a checkpoint, if a `queued` job of higher `priority` exists and the corpus is at its running limit, the runner sets its job `queued` and releases it. Ingestion outranks embedding backfill. |
| STO-166 | **Crash recovery.** A new lease holder sets every `running` job of an older `lease_generation` to `queued`. A job so returned `data.worker.max_crash_resumes` (3 `[CAL]`) times becomes `failed` with `STO_JOB_CRASH_LOOP`, so a document that kills the process cannot loop forever. |
| STO-167 | `dead_letters` is the list across runs (MST-042, ING-292, MOD-023). A repeat failure of the same (`kind`, `subject`, `step`) updates the open row's `attempts`, `message` and `last_seen_at` instead of adding one; a later success for the subject sets `resolved`. A job's `dead_letter_count` counts rows with its `job_id`. |
| STO-168 | `run_reports` holds one JSON report per job, written in the transaction that moves the job to a final state (MST-093). Finished jobs and reports are kept `data.jobs.retention_days` (30 `[CAL]`), failed ones twice as long; `purge_finished_jobs(older_than)` is a primitive for spec 13. |
| STO-169 | **Work items** (MOD-020). Any server process may, one `BEGIN IMMEDIATE` transaction each: lease a batch with `UPDATE work_items SET state='leased', batch_id=?, lease_token=?, lease_expires_at=? WHERE item_id IN (SELECT item_id FROM work_items WHERE state='pending' AND role=? ORDER BY created_at LIMIT ?) RETURNING *`; sweep expired leases (back to `pending` with `lease_expiries` + 1, or to the dead-letter list at the limit); accept or reject results. Accepting writes the artifact (spec 01), its links and the item state together. Only enqueueing items and the steps using accepted outputs need the worker lease. |

**The lease.** One lease per corpus, in two parts: an OS file lock on `worker.lock` (detects an exited holder at once) and a `worker_leases` registry row (detects a stalled holder and carries identity).

| Term | Value |
|---|---|
| `holder_id` | `wk_` + UUIDv7, new per process start (master section 5) |
| Heartbeat interval | `data.worker.heartbeat_s`, 10 s `[CAL]` |
| Lapse time | `data.worker.lapse_s`, 60 s `[CAL]` (six missed beats) |
| Election poll | `data.worker.election_poll_s`, 30 s `[CAL]` |
| Library | `filelock` (MIT), OS-level lock class only (research 04, section 9.4). `portalocker` (BSD-3) is the fallback; both gave working exclusive locks on Windows `[LIT]` (research 04, section 11.3) |

**Acquire** `try_acquire(corpus_uid)`:

1. If this process holds the lease, return `held`.
2. Try the exclusive lock on `worker.lock` without waiting.
3. Lock taken: in one registry `BEGIN IMMEDIATE` read the row. If there is no row, or `holds_os_lock = 1` (the earlier holder had the lock and lost it, so it is dead), or the heartbeat is older than the lapse time: write this `holder_id`, `generation` + 1 (1 if no row), `holds_os_lock = 1`, `heartbeat_at` now, `yield_requested = 0`; commit; go to step 6. Otherwise (a holder took over from a stalled one, holds no lock, and has a fresh heartbeat) release the lock and return `held_elsewhere`.
4. Lock not taken: read the row. If it is missing or the heartbeat is within the lapse time, return `held_elsewhere` (and set `yield_requested` if the caller asked to yield).
5. Heartbeat lapsed while the lock is still held (a stalled or suspended process): in one `BEGIN IMMEDIATE` read the row again; if still lapsed, write this `holder_id`, `generation` + 1, `holds_os_lock = 0`; commit. Otherwise return `held_elsewhere`. The stalled process is fenced by the generation (STO-162), not killed.
6. As new holder: set `running` jobs of older generations `queued` (STO-166); tombstone stale vector ids (STO-115); run `collect_orphans` in dry-run safe form for `tmp/` only (STO-282); start the heartbeat thread; run `wal_checkpoint(PASSIVE)`.

**Heartbeat.** Every interval run `UPDATE worker_leases SET heartbeat_at=? WHERE corpus_uid=? AND holder_id=? AND generation=?`. Zero rows means the lease was taken: stop at the next checkpoint (`LeaseLost`), release the file lock if held, log at warning. A busy registry is retried within the interval, so a stall of a few seconds costs nothing.

**Release.** On normal exit, after the current unit commits: set running jobs `queued` (paused ones stay), `wal_checkpoint(TRUNCATE)`, delete the registry row, release the file lock.

| ID | Requirement |
|---|---|
| STO-190 | Only the lease holder writes corpus content or runs that corpus's jobs (MST-032), and the procedure above is the only way to become holder. |
| STO-191 | A server process tries to acquire at start, whenever it enqueues a job on a corpus, and every `election_poll_s` while jobs it could run exist. `retrellys worker` (MST-034, spec 11) competes through the same function for all corpora with queued jobs and may pass `yield`, which asks the holder to release at its next checkpoint; that holder does not re-acquire for `2 * election_poll_s`. The standalone worker exits after `--idle-exit` seconds with no runnable job, releasing cleanly, and writes the same run reports and telemetry (MST-110) as an in-process worker. |
| STO-193 | **File-lock pitfalls to avoid.** (a) Never use the library's soft-lock class, which leaves stale files after a crash. (b) `worker.lock` is only ever locked: never read, written or opened otherwise in any process (on Windows a locked range makes other handles fail to read; on POSIX closing any handle can drop a lock). Identity lives in the registry row. (c) One lock object per corpus per process, shared by all threads and configured to be usable from any thread. (d) Never depend on the lock file being deleted; leave it, and ignore a failed removal on release. (e) Never delete or replace a file another process may have open (hence generation-numbered vector files, STO-116). (f) Never rely on the lock over a network share (STO-013). A test runs three processes racing to acquire, release and re-acquire in a loop and checks that two never hold the lease at once. |
| STO-194 | A running job survives the exit of every process: it stays `running` until a new holder recovers it (STO-166). Storage returns `heartbeat_age` and the holder for a corpus so spec 13's `job_status` can show it, and the notice `STO_NO_WORKER` when no holder exists. |
| STO-195 | A holder that finds `LeaseLost` abandons its transaction (rolled back by STO-162), stops its heartbeat and starts no new unit. Because units are idempotent by key, a stalled holder that resumes and races once with its successor changes nothing the successor would not also write. |

## 13. Multi-process rules

| ID | Requirement |
|---|---|
| STO-230 | Any number of processes may read a corpus at once, including while a writer commits. A reader sees the last committed snapshot, is not blocked by the lease holder `[LIT]` (research 04, section 9.1) and never waits for a worker to be idle. Readers and the holder may map the same vector file; only the holder writes to it, by appending and tombstoning (STO-111, STO-115). |
| STO-231 | **WAL checkpoints.** SQLite runs its passive checkpoint at 1,000 pages. The lease holder also runs `wal_checkpoint(PASSIVE)` after each job and at idle, and `wal_checkpoint(TRUNCATE)` at idle, at release, and when the WAL exceeds `data.sqlite.wal_truncate_bytes` (256 MiB `[CAL]`); a TRUNCATE blocked by a reader is retried at the next tick. The risk is checkpoint starvation, where overlapping readers let the WAL grow without bound `[LIT]` (research 04, section 9.1, risk 9). The defence is short read transactions (STO-052) and these checkpoints; WAL size appears in disk usage (STO-301). |
| STO-233 | Several processes may write the registry, job rows, job control, work items and approvals at once, each briefly and with retry (STO-055). Measured: 3 writer and 3 reader processes, 30,000 of 30,000 rows, zero errors, 10.5 s on Windows 11 `[LIT]` (research 04, sections 9.1, 11.1). |
| STO-234 | **Network and synced folders** are unsupported: refused or warned per STO-013, because the shared-memory `-shm` file needs one host `[LIT]` (research 04, section 9.1). Copying a live corpus directory by hand is also unsupported; use `copy_consistent` (STO-300) or spec 13's export and snapshot. |

## 14. Migrations (MST-120)

| ID | Requirement |
|---|---|
| STO-250 | A database is ours when `application_id` matches. A file with another value, or none and with tables, raises `STO_NOT_OUR_DB` and is never modified. An empty file is initialized. |
| STO-251 | Migrations are numbered scripts, `storage/migrations/<db>/NNNN_<name>.sql` (or `.py` where data must be rewritten), `<db>` being `corpus`, `registry` or `querylog`, from 0001, applied in order. `user_version` is the highest applied number and `schema_migrations` lists each with the script's SHA-256. Forward-only: no down scripts, and an applied script is never edited. The registry and query log use the same runner and rules. |
| STO-252 | **Older plugin, newer database.** If `user_version` exceeds the highest migration the code knows: when `min_compatible_version` (a row in `corpus_meta` and the other databases' meta tables) is not above the code's highest, the database opens read-only with the notice `STO_SCHEMA_NEWER_READONLY`; otherwise it is refused with `STO_SCHEMA_TOO_NEW` (not retryable; hint: update the plugin). Nothing is written. A migration sets `min_compatible_version` to its own number unless it declares itself additive (new tables, columns or indexes only). |
| STO-253 | **Newer plugin, older database**, applied automatically when the database is opened for writing (a read-only open never migrates). (1) Take `migrate.lock`, waiting up to 60 s `[CAL]`; another process may have migrated, so re-read `user_version` and stop if current. (2) Check free space of at least 1.2 times the database size, else `STO_MIGRATION_NO_SPACE`. (3) Copy the database file with the SQLite backup interface to `migrations-backup/corpus.db.v<from>.bak` (registry: `<data home>/backups/registry.db.v<from>.bak`); storage makes this copy itself, and spec 13 lists it among the corpus's snapshots with `kind = migration`. (4) Run each pending script in its own transaction that also sets `user_version` and writes `schema_migrations`. (5) Log counts at info and keep the newest `data.migrations.keep_backups` (2 `[CAL]`) copies. A failing script rolls back to the last good version and raises `STO_MIGRATION_FAILED` naming it; the copy stays. |
| STO-255 | A migration that changes a virtual table (`chunk_fts`) states whether it rebuilds it. A rebuild is enqueued as a job, never run in the opening transaction, and lexical search reports itself unavailable until it ends. |
| STO-257 | Each migration has a test that builds the previous schema with representative rows, applies the migration and checks the rows and `integrity_check`. A bundle newer than the code is refused by spec 13 before it reaches storage (MST-122). |

## 15. Query-log database (storage rules only)

`logs/queries.db` is one WAL file for all corpora. Spec 14 owns its tables, fields and retention.

| ID | Requirement |
|---|---|
| STO-270 | It is never part of a corpus directory, snapshot or export (D-018), has no foreign keys to other databases, and refers to corpora by `corpus_uid` and to evidence by `chunk_id` and `source_version_id`, never `chunk_seq`, so rows survive a rebuild or import. Deleting the file loses only history. |
| STO-271 | It has many writers. Entries from one query are buffered and written in one transaction at its end with `data.querylog.busy_timeout_ms` (250 `[CAL]`); on busy it retries once, then drops the entry and counts the drop. A log failure never fails or slows a query. |
| STO-272 | Retention and purge use ordinary deletes followed by `incremental_vacuum` (`auto_vacuum = INCREMENTAL` at creation). |

## 16. Consistency and repair primitives

Spec 13's `doctor` calls these. Each returns a structured report and takes `dry_run` (default true) where it can change anything.

| ID | Requirement |
|---|---|
| STO-280 | `check_data_home()`: the registry opens; each registered path exists and holds a `corpus.db` with the right `corpus_uid`; unregistered directories (STO-017); leftover `*.tmp`; `application_id` and `user_version` of each database. |
| STO-281 | `check_corpus(level)`. `quick`: `PRAGMA quick_check`, `application_id`, schema version. `full` adds `PRAGMA integrity_check`, `foreign_key_check` and the following, each reporting a count and up to 20 `[CAL]` examples: (1) placements whose chunk text differs from the extracted text (DAT-010; sampled at `data.check.sample_pct`, 5 `[CAL]`, unless `full`); (2) `indexed` chunks without a keyword row, and `count(*)` of `chunk_fts` against indexed chunks; (3) unindexed chunks present in an index; (4) chunks with no placement in a retained version (DAT-011); (5) vector-file ids without a non-orphan row, non-orphan rows missing from file and delta, a header that disagrees with SQLite (STO-110); (6) `originals` rows without a file and files without a row; (7) the same for figure crops; (8) the audit of DAT-170; (9) `running` jobs with no live lease. |
| STO-282 | `collect_orphans(apply)` deletes: `tmp/` files older than a day; vector generations that are not the current one of a non-retired space (STO-116); unreferenced originals and crops; `embeddings` rows past the grace (STO-103); chunks with no placement in a retained version; then runs `incremental_vacuum`. It reports bytes freed per category, deletes only what a check has classed as unreferenced, and never touches `ledger_events`, `origin_records` or `extracted_texts`. |
| STO-283 | `rebuild_keyword_index()` is a job under the lease. It creates `chunk_fts_new`, fills it in batches from `chunks` and the valid `context_prefix` artifacts (MST-064; identifiers split per STO-092) and, in one transaction, drops the old table, renames the new one and raises the epoch. Queries use the old table until then. No content job runs meanwhile, because the holder is running it. |
| STO-284 | `rebuild_vector_file(fingerprint)` (STO-113) and `rebuild_derived(corpus)`, which runs STO-283, rebuilds every vector file and drops all approximate indexes; afterwards search returns the same results as before (STO-001). If `embeddings` itself is damaged the only remedy is a job that re-embeds every `indexed` chunk, reusing rows through STO-102. |
| STO-286 | A repair that finds loss in a base table invents nothing: it reports the damage and offers restore from a snapshot (spec 13). The primitives change only derived structures and unreferenced files. |

## 17. Primitives for other specs

| ID | Requirement |
|---|---|
| STO-300 | `copy_consistent(corpus, dest, options)` writes a transactionally consistent point-in-time copy with `VACUUM INTO` (the target must not exist; research 04, sections 10.1, 11.3) without stopping any process. `result_cache` and `llm_cache` are always left empty in a copy, because a cached entry may hold text drawn from another corpus (QRY-184). Options: `empty_tables` (for example `pair_verdicts`, `conflict_observations`) and `reset_runtime_state` (`running` jobs to `queued`, delete `job_checkpoints`, clear work-item leases). It holds one read snapshot, so a WAL checkpoint cannot finish meanwhile, which is acceptable for one copy. It returns the copy's `index_epoch` (read from the copy), size and time. Vector files are not copied; they are rebuilt (STO-284). The caller copies originals and crops from `list_originals` and the copy's `figures` rows and reports any file gone by then. |
| STO-301 | `disk_usage(corpus)` returns bytes by category: `database` split into text (`chunks`, `extracted_texts`), keyword index, embeddings, graph, provenance, tables and figures, artifacts, jobs and reports, other; `wal`; `vector_files` per fingerprint with state and generation; `ann_indexes`; `originals` (bytes stored once, bytes counting every version using an object, purged versions, versions never stored: DAT-057); `figure_crops`; `evals`; `tmp`; `migrations_backups`; and `reclaimable` (free pages, tombstoned vector rows, orphan embeddings, old generations, retired spaces). Per-table sizes use the `dbstat` virtual table when the SQLite build has it, else are estimated from row counts and marked `estimated` (open point 8). |
| STO-302 | `corpus_counts(corpus)` returns sources, versions by status, chunks, indexed chunks and the STO-105 coverage in one read transaction, for `corpus_info` and `status`. `purge_finished_jobs`, `purge_originals` (STO-143), `delete_space` (STO-107), `delete_corpus` (STO-017) and `set_corpus_path` are the housekeeping primitives; each is one named operation, logs at info with counts and returns what it freed. |

## 18. Storage interfaces (MST-040, D-005)

The defaults are embedded. A server-class backend implements the same `Protocol`s: `CorpusStore` as a unit (SQLite stays the reference, STO-001), `KeywordIndex` and `VectorIndex` separately (for example Postgres full text with pgvector, or Qdrant), `OriginalsStore` over object storage. It keeps the transaction and epoch rules of sections 4 and 11.

| Protocol | Operations | Default | Later alternatives |
|---|---|---|---|
| `Registry` | `list_corpora`, `get_corpus`, `register`, `unregister`, `set_state`, repositories for profiles, groups, rulings, conflict observations, pending approvals, audit, ledger and budgets, snapshots; `rediscover_corpora`; `resolve_data_home`, `check_path`, `corpus_dir`, `cache_dir` | `registry.db` | none |
| `CorpusStore` | `open(corpus, mode)`, `read()` and `write()` transaction contexts, `settings`, `meta`, `epoch`, `bump_epoch`, repositories per entity group (sources, versions, texts, chunks, placements, tables, figures, artifacts, graph, conflicts, rulings, verdicts), `copy_consistent`, `disk_usage`, `corpus_counts` | `corpus.db` | A server database |
| `KeywordIndex` | `add(chunk_seq, fields)`, `remove(chunk_seqs)`, `search(query, filters, weights, limit)`, `trigram_search`, `count`, `rebuild` | `chunk_fts` | tantivy, server full text |
| `VectorIndex` | `ensure_space`, `add(rows)`, `find_vector`, `copy_vector`, `get_vectors`, `orphan`, `tombstone`, `search_dense(fingerprint, vector, k, allowed)`, `coverage`, `build_beside`, `activate_space`, `abort_build`, `delete_space`, `rebuild`, `compact` | `embeddings` plus mapped file | LanceDB, pgvector, Qdrant |
| `ApproxIndex` | `offer`, `build`, `check_recall`, `search`, `drop` | usearch (optional) | LanceDB |
| `OriginalsStore` | `put(stream)`, `open(hash)`, `exists`, `purge(hashes)`, `list(exclude_secret)`, `usage` | Directory | Object storage |
| `JobQueue` | `enqueue`, `claim_next`, `checkpoint`, `set_control`, `finish`, `requeue_orphaned`, `list`, `get`, `dead_letters`, `purge_finished`; work items: `add_items`, `lease_batch`, `sweep_expired`, `accept`, `reject`, `counts` | Corpus tables | Server queue |
| `WorkerLease` | `try_acquire`, `heartbeat`, `release`, `status`, `request_yield` | `filelock` plus registry row | Server advisory lock |
| `GraphStore` | `add_nodes`, `add_edges`, `remove_for_chunks`, `neighbors`, `edges_iter`, `project_csr` | Corpus tables | LadybugDB (optional extra) |
| `Maintenance` and `Migrator` | `check_data_home`, `check_corpus`, `collect_orphans`, `rebuild_*`; `current_version`, `pending`, `migrate`, `backup` | In-house | none |

| ID | Requirement |
|---|---|
| STO-320 | The `Protocol`s live in `retrellysrag.storage` with type annotations, and callers import only from it. Each has a contract test suite every implementation must pass. Return values are the dataclasses of `retrellysrag.model`, never `sqlite3.Row`, a NumPy array or a third-party type (MST-041); search methods return `(chunk_seq, score)` pairs that `CorpusStore` resolves to `chunk_id`. |

## 19. Size and speed expectations

Measured figures are from the reference laptop, shared, with synthetic 384-d data (research 04, section 0). `[CAL]` figures are estimates until the milestone benchmark confirms them.

| Quantity | 100k chunks | 1M chunks | Source |
|---|---|---|---|
| Exact search, one query, 384-d, warm | 15 ms or less `[CAL]` (9 ms per query in a batch of 50 `[LIT]`) | 81 ms median `[LIT]` | research 04, 6.2 |
| Exact search at 1024-d | 40 ms or less `[CAL]` | 220 ms or less `[CAL]`; about 4 GB page cache `[LIT]` | research 04, 6.2 |
| Vector file, 384-d | 154 MB `[LIT]` | 1.54 GB `[LIT]` | research 04, 6.2 |
| `embeddings` in SQLite, 384-d float16 | 77 MB `[CAL]` | 0.77 GB `[CAL]` | arithmetic |
| Keyword index | 63 to 78 MB per 37k code chunks `[LIT]`; at most twice the indexed text `[CAL]` | at most twice the indexed text `[CAL]` | research 04, 7.2 |
| Keyword query | 0.1 to 0.4 ms at 37k chunks `[LIT]` | 50 ms or less `[CAL]` | research 04, 7.2 |
| Keyword index build | 12 s plus 85 s identifier splitting `[CAL]` (37k chunks: 3.3 s plus 22.8 s `[LIT]`) | 5 min plus 10 min splitting, or less `[CAL]` | research 04, 7.2 |
| Vector file rebuild from SQLite | 10 s or less `[CAL]` | 2 min or less `[CAL]` | none measured |
| Approximate index build | 58 s `[LIT]` | 466 s `[LIT]` | research 04, 6.2 |
| `corpus.db` total (text, keyword, float16 vectors, provenance) | 0.4 to 0.6 GB `[CAL]` | 4 to 6 GB `[CAL]` | estimate |

| ID | Requirement |
|---|---|
| STO-340 | Each `[CAL]` figure has a benchmark in the M1 plan, run on the reference configuration, that reports the measured value beside it. A result more than 50% worse than the figure is raised at the plan review and the figure here is revised. The exact path is the default at every size up to 1M chunks of at most 768 dimensions (research 04, section 12.1). |

## 20. Configuration keys

All under `data` or `hardware` (spec 12 compiles them).

| Key | Type | Default | Meaning |
|---|---|---|---|
| `data.home` | text | platform default (STO-010) | Redirect to the data home (STO-011) |
| `data.allow_unsafe_paths` | bool | false | Allow a path under a cloud-sync folder |
| `data.sqlite.synchronous` | enum | `NORMAL` | `NORMAL` or `FULL` |
| `data.sqlite.busy_timeout_ms` | int | 30000 `[LIT]` | Busy wait |
| `data.sqlite.read_txn_max_s` | number | 2 `[CAL]` | Longest ordinary read transaction |
| `data.sqlite.wal_truncate_bytes` | int | 268435456 `[CAL]` | WAL size that triggers a TRUNCATE checkpoint |
| `data.text.compression_level` | int | 6 `[CAL]` | zlib level for extracted text |
| `data.keyword.split_identifiers` | bool | true | Fill the `ident` column |
| `data.keyword.trigram` | bool | false | Create `chunk_trgm` |
| `data.vectors.db_dtype` | enum | `float16` | `float16` or `float32` in SQLite |
| `data.vectors.headroom_pct` | int | 10 `[CAL]` | Spare capacity of a new generation |
| `data.vectors.compact_tombstone_pct` | int | 20 `[CAL]` | Tombstone share that triggers compaction |
| `data.vectors.search_block_rows` | int | 65536 `[CAL]` | Rows scored per block |
| `data.vectors.delta_max_rows` | int | 50000 `[CAL]` | Delta size that raises the notice |
| `data.vectors.rebuild_batch_rows` | int | 50000 `[CAL]` | Rows read per batch when rebuilding |
| `data.vectors.reuse_grace_hours` | int | 24 `[CAL]` | Time an orphaned vector stays reusable; 0 disables |
| `data.vectors.sqlite_scan_rows` | int | 20000 `[CAL]` | Corpus size below which no file is used |
| `data.ann.offer_bytes` | int | 6442450944 `[CAL]` | Matrix size at which an approximate index is offered |
| `data.ann.offer_p95_ms` | int | 300 `[CAL]` | Exact-search p95 at which it is offered |
| `data.ann.min_recall` | number | 0.95 `[CAL]` | Floor for using it |
| `data.ann.recall_samples` | int | 200 `[CAL]` | Queries for the recall check |
| `data.worker.heartbeat_s` | int | 10 `[CAL]` | Heartbeat interval |
| `data.worker.lapse_s` | int | 60 `[CAL]` | Heartbeat age after which a lease may be taken |
| `data.worker.election_poll_s` | int | 30 `[CAL]` | Interval between acquire attempts |
| `data.worker.max_running_jobs` | int | 1 `[CAL]` | Running jobs per corpus |
| `data.worker.max_crash_resumes` | int | 3 `[CAL]` | Crash recoveries before a job fails |
| `data.jobs.retention_days` | int | 30 `[CAL]` | Finished jobs and reports kept |
| `data.migrations.keep_backups` | int | 2 `[CAL]` | Pre-migration copies kept per database |
| `data.check.sample_pct` | int | 5 `[CAL]` | Share of placements sampled by a non-full check |
| `data.querylog.busy_timeout_ms` | int | 250 `[CAL]` | Query-log write wait |
| `hardware.search_threads` | int | 0 (automatic: physical cores, at most 4) `[CAL]` | BLAS threads for vector search. Model inference uses `hardware.threads` and `hardware.background_threads` (MOD-054) |
| `hardware.max_open_vector_files` | int | 16 `[CAL]` | Mapped vector files per process |

## 21. Milestones (D-041) and needs from other specs

| Milestone | Delivers |
|---|---|
| M0 | Data home and path checks (STO-010 to STO-019); registry (except tables of later specs); corpus database connections, base tables through `derived_artifacts` and `derivation_links`, `index_epoch`; migrations (section 14); jobs, checkpoints, run reports, dead letters, worker lease and the standalone worker (section 12); consistency checks; `copy_consistent`; originals store; query-log file rules |
| M1 | `chunk_fts` and identifier splitting; `tables`, `table_cells`; `secret_findings`; `golden_queries`, `golden_entries`, `eval_records` and the `evals/` directory (spec 14); `embedding_spaces`, `embeddings`, vector files, search, coverage, rebuild, compaction, reuse (sections 6 to 8); orphan collection; `disk_usage`; the `[CAL]` benchmarks (STO-340) |
| M2, M3 | `conflict_observations`, `rulings`, `ruling_members`, `pair_verdicts` in both databases (M2); `build_beside`, `activate_space`, retire and rollback (STO-124, M3) |
| M4 | `work_items` and the lease and accept transactions (STO-169); `llm_cache` and `llm_cache_inputs` |
| M5, M6 | `graph_nodes`, `graph_edges` and their migrations (M5); additions for entity merging, communities and reports (M6) |
| M7 | `figures` and crops; the approximate index (section 9); hardened registration of external paths |

| Need | From | Met by |
|---|---|---|
| Store the index epoch (MST-123) | Spec 01 open point 2 | Section 11 |
| Remove chunks from all indexes atomically in the propagation transaction | Spec 01 open point 2 | STO-060, STO-093, STO-103, STO-117 |
| Compact the vector file; meaning of `storage_ref` | Spec 01 open point 2 | STO-114; STO-140 |
| Table cell grid | Spec 03, ING-140 | `tables`, `table_cells` (section 5) |
| Figure crops | Spec 03, ING-150 | `figures`, STO-145 |
| Dead-letter list across runs | Spec 03, section 22 | `dead_letters`, STO-167 |
| `processing_fingerprint` and `parse_status` columns | Spec 03, section 22 | `source_versions` (section 5) |
| Hash of index text beside the vector; lookup by fingerprint and hash | Spec 04 | STO-102 |
| Conflict observations: one corpus, its database; several, the registry | Spec 08, section 12 | `conflict_observations` (sections 3, 5) |
| Rulings: user scope in the registry, corpus scope in the corpus database | Spec 08, CFL-134 | `rulings`, `ruling_members` |
| Pair-verdict cache, deletable at any time | Spec 08, 12.5 | `pair_verdicts`, STO-076 |
| Work items linked to a job, leased and accepted without the worker lease | Spec 09, MOD-020 | `work_items`, STO-169 |
| New vector file beside the old one; `retired` state | Spec 09, MOD-152, MOD-156 | STO-101, STO-124 |
| `truncated` flag | Spec 09, MOD-154 | `embeddings.truncated`, STO-105 |
| Weight cache and catalog files under the data home | Spec 09 | Section 2 tree |
| LLM-written summaries apart from graph nodes and edges | MST-142 | `derived_artifacts`; `graph_*` hold no summary text |
| Pending approvals | MST-133 | `pending_approvals`, STO-032 |
| Per-version secret findings, scan mode and rule-set version; `secure_delete` | Spec 15, SEC-072, SEC-073, open point 7 | `secret_findings`, `source_versions` (section 5); section 4 |
| Snapshot and export primitive; disk usage by category | Spec 13 | STO-300, STO-301 |
| Keyword rows and vectors for indexable derived artifacts | Spec 04, TIR-029, TIR-220 | STO-096, STO-108 |
| Replacing a vector when index text changes; reading stored vectors | Spec 04, TIR-063; spec 08, section 4.2 | STO-109; STO-106 |
| A graph generation counter apart from the index epoch | Spec 04, TIR-142, TIR-275 | STO-154 |
| A table for the query-time LLM cache | Spec 04, TIR-276 | `llm_cache`, `llm_cache_inputs` (section 5) |
| A result cache table that copies leave empty and any process may write | Spec 05, QRY-180, QRY-184 | `result_cache` (section 5), STO-300 |
| A place for escalation state, probes, decisions, recommendations and pilots | Spec 06, open point 1 | `eval_records` with `esc_*` kinds (section 5) |
| Golden queries in the corpus database, so snapshot, export and deletion carry them | Spec 14, EVL-073 | `golden_queries`, `golden_entries` (section 5) |
| Signal-validation records per corpus; run reports as files in the corpus directory | Spec 14, section 7.2 and EVL-155 | `eval_records` (section 5); `evals/` (section 2) |
| The query log refers to a corpus by `corpus_uid` and to evidence by `chunk_id` | Spec 14, section 2.1 | STO-270 |

## Open points

1. **Contentless FTS5 on the bundled SQLite.** `contentless_delete` and renaming a contentless table (STO-283) come from the SQLite documentation (research 04, section 7.1) and were not run on the uv-managed interpreter. M1 tests must confirm both, or STO-093 falls back to an external-content table.
2. **Orphaned vectors (STO-103).** Settled: spec 01 (DAT-147) now allows a removed chunk's vector to be kept for the grace period and excludes it from the DAT-170 audit.
3. **`parse_status` value `no_text`.** Settled: spec 01 section 2.1 now lists it.
4. **Corpus configuration layer.** Settled: spec 07 section 5 and CFG-035 confirm `corpus_settings`, and spec 12 section 5 marks the keys that affect queries.
5. **Vector normalization.** Settled: spec 09's catalog `normalize` field describes the provider's output only; storage always normalizes (STO-100). A model whose publisher intends un-normalized dot-product ranking is therefore ranked by cosine.
6. **Unmeasured platform behaviour.** The atomicity of the 32-byte counter write as seen by a mapped reader (STO-111), the lock library's handling of lock files on release and across threads (STO-193), and unlinking a mapped generation on each system come from documentation and general platform knowledge, not from the research. M0 and M1 carry tests for them.
7. **Cache tables.** Settled for spec 04: its query-time LLM cache is `llm_cache` with `llm_cache_inputs`, and propagation deletes entries whose inputs include a lost chunk (spec 01, section 9, step 8). Settled for spec 05: its result cache is `result_cache`, keyed on the index epochs of the corpora searched (QRY-180). Every cache follows the pair-verdict rule (deletable at any time, no dependents) and is among the `empty_tables` choices (STO-300).
8. **Unmeasured figures and builds.** The `dbstat` virtual table (STO-301) depends on the SQLite build and was not checked on the uv-managed interpreter. Vector file rebuild time, `VACUUM INTO` time and space on a multi-gigabyte corpus, total `corpus.db` size at 1M chunks and keyword query time at 1M chunks are estimates. The research measured exact search, multi-process SQLite and the keyword experiment on synthetic or code data only, on a shared machine.
9. **Plugin data directory.** Settled: Claude Code gives it as `${CLAUDE_PLUGIN_DATA}`, which the launcher passes to the server as `RETRELLYSRAG_PLUGIN_DATA` (PLG-033). STO-019 states the caches-only rule and the fallback.
