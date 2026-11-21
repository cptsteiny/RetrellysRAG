# 02 - Storage

| | |
|---|---|
| Status | in review |
| Last changed | 2026-11-21 |
| Implements decisions | D-005, D-016 (storage side), D-017 (storage side), D-018 (STO-270), D-025, D-029, D-031, D-050, D-051, D-052, D-032 (registry tables of linked groups), D-038 (data-home layout), D-040 (audit, caches and snapshot tables), D-041; D-058 (STO-164); D-077; D-100; D-102 |
| Requirement prefix | `STO` |
| Depends on | `00-master-spec.md`, `01-data-model-and-provenance.md`; interfaces to 03, 04, 07, 08, 09, 13, 14 (section 21) |

## 1. Purpose

Storage decides where every byte lives and how several processes share it safely. It defines the data home, the registry database, one database per corpus, the keyword index, the vector files, the originals store, the job queue and worker lease, migrations, repair primitives and the `Protocol`s callers program against. It is the physical schema for the logical entities of specs 01, 08 and 09. It owns no tool. Research basis: research 04, sections 6, 7, 9, 10.3, 11, 12, 13. Figures marked `[LIT]` were measured on the reference laptop (i7-1065G7, 16 GB, shared with other jobs, synthetic 384-d vectors), so latencies are upper bounds (research 04, section 0).

| ID | Requirement |
|---|---|
| STO-001 | SQLite is the source of truth (MST-019). A **derived file** (a vector file, an approximate index, a file in a `tmp/` directory, the plugin cache of STO-019) is rebuildable from the databases, and deleting one loses no information. The other files outside the three databases are not derived: the originals store and figure crops (section 10), `config.toml`, `models/catalog/user.toml`, model weights, `snapshots/`, `backups/`, `migrations-backup/` and `evals/` reports. Losing one loses data or costs a download or a re-parse, and nothing rebuilds it (a crop is rebuilt only by parsing an original that a purge may have removed). |
| STO-002 | Storage uses the stdlib `sqlite3`. On open it requires SQLite 3.43 or later (`contentless_delete`, research 04, section 7.1) with FTS5, and `RETURNING` (3.35). Otherwise it raises `STO_SQLITE_UNSUITABLE` naming the version found and the fix (use the uv-managed Python, MST-051). The reference machine had 3.50.4 `[LIT]`. |
| STO-003 | Hashes are SHA-256 lowercase hex (MST-060), including originals and text. |
| STO-004 | No subpackage other than `storage` opens a database, vector file or originals object directly. Callers use the `Protocol`s of section 18 (MST-040, MST-041). |

## 2. Data home

```
<data home>/
├── config.toml                  user configuration (spec 12)
├── registry.db                  section 3
├── migrate.lock                 lock target for registry migration (STO-253)
├── models/                      catalog/ (community.toml, user.toml, drafts.toml), weights/<key>/<revision>/, bakeoffs/ (spec 09)
├── logs/                        queries.db (section 15); migrate.lock (STO-253)
├── snapshots/<corpus_uid>/      files owned by spec 13
├── backups/                     registry and query-log migration copies (STO-253)
├── cache/                       plugin cache when the host gives no plugin data directory (STO-019)
├── tmp/                         scratch; files older than `data.tmp.max_age_hours` are collectable (STO-279)
└── corpora/<corpus_id>/         one directory per corpus:
    ├── corpus.db (+ -wal, -shm)
    ├── migrate.lock             lock target for corpus migration (STO-253)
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
| STO-011 | Resolution order, first match wins: the `--data-home` argument; the environment variable `RETRELLYSRAG_HOME`; the `data.home` key in the `config.toml` at the default location (a redirect: the default directory then holds only that file); the default. The setup prompt (D-038) writes the redirect through `retrellys setup --data-home` (PLG-051). No MCP tool call writes `data.home` (CFG-203); only the CLI, run by the user at an interactive terminal, and a hand edit of `config.toml` do. |
| STO-012 | **macOS additions to the path check** (D-052; research 10, part B). A database file that has been evicted to a placeholder (dataless) is refused with `STO_PATH_SYNCED`. A path under `~/Desktop` or `~/Documents` gets the notice `STO_PATH_MAYBE_SYNCED`, because iCloud's Desktop and Documents sync works in place and has no reliable cheap test; it is not refused. On every system, a file-system type not on the known-local list (`apfs`, `hfs`, `ntfs`, `refs`, `ext4`, `xfs`, `btrfs`, `zfs`, `tmpfs` and the others the M0 tests confirm) gets the same notice. `data.allow_unsafe_paths` silences the notice and lifts the sync refusals. |
| STO-013 | **Path check** on the data home and every corpus directory at creation, registration and open. The path is resolved through symbolic links first (D-052). A network filesystem (UNC path or remote drive on Windows; `nfs`, `cifs`, `smbfs`, `afpfs`, `webdav`, `sshfs`, any type whose name contains `fuse`, `9p` per `psutil.disk_partitions`) is refused with `STO_PATH_NETWORK`: WAL needs one host `[LIT]` (research 04, section 9.1, verified for network drives). A path under a cloud-sync folder (a path component that starts with `OneDrive`, `Dropbox` or `Google Drive`, so that `OneDrive - <organisation>` is caught; a component that equals `iCloudDrive`, `Mobile Documents`, `Box` or `Box Sync`, so that a folder such as `Boxes` is not; or on macOS anything under `~/Library/CloudStorage/` or `~/Library/Mobile Documents/`, STO-012) is refused with `STO_PATH_SYNCED` unless `data.allow_unsafe_paths` is true, because sync clients and scanners may hold files open (research 04, section 9.1, marked unverified there). Both checks are heuristics and the hint says so. The M0 tests found the temporary file systems of the three test systems to be `apfs`, `ntfs` and `ext4`, all on the known-local list, and on a real Mac every folder under `Mobile Documents` was refused by this path rule `[LIT]` (`docs/research/benchmarks/m0-platform-measurements.md`, file-system names); the rest is open point 10 (a). |
| STO-014 | On Windows an absolute path is passed with the extended-length prefix (`\\?\`), so a long external corpus path plus `originals/ab/<64 hex>` stays under the limit. Names the plugin creates are lowercase ASCII. The M0 tests confirmed on Windows that SQLite and the lock library open such a path. |
| STO-015 | A corpus may live at any local path. **Registering** a directory checks it holds a `corpus.db` with our `application_id`, reads `corpus_uid` and `corpus_id` from `corpus_meta`, refuses a `corpus_uid` already registered (`STO_CORPUS_DUPLICATE_UID`) or a `corpus_id` already taken (`COR_ID_EXISTS`, spec 07) unless the caller gives `as_id` (spec 07, section 3.2), a free id that is written to the registry row only, and adds a registry row with `location_kind = external`. It writes nothing into the directory. Nothing in a corpus directory holds an absolute path, so moving it and registering it again relocates it. |
| STO-016 | The registry row's path is authoritative: renaming a `corpus_id` does not move the directory, and a restore may place the corpus in a new directory named `<corpus_id>.r<n>` under `corpora/` (OPS-161). A directory's name therefore need not equal the `corpus_id`. A registered path that no longer exists sets the corpus `missing` with the notice `STO_CORPUS_PATH_MISSING`; the row is never removed automatically. |
| STO-017 | **Creation:** create the directory and database (with `corpus_meta`), then insert the registry row. **Deletion:** set registry state `deleting`, remove the directory (retrying a locked file as STO-140 does), then delete the registry row and its `worker_leases` row in one transaction (the only time a lease row is deleted, STO-196). A directory under `corpora/` with no row is reported `unregistered` (STO-280) and never deleted by that check. Directories and files are created through spec 15's `private_dir` and `private_file` (SEC-220): the data home, each corpus directory, the databases and their `-wal` and `-shm` files. |
| STO-019 | The plugin data directory the host provides (D-025) holds caches only: anything there can be deleted and recreated at the cost of download or compute time (the launcher's virtual environment `venv/`, PLG-033; tokenizer and grammar prefetch copies, runtime compilation caches, wheel caches). It never holds the registry, a corpus, configuration, weights, catalogs, logs or snapshots. With no such directory the cache is `<data home>/cache/`. The data home's `cache/` also holds `plugin-env`, the environment record of PLG-037 (D-100), itself a cache. |

## 3. Registry database

`registry.db` is one WAL file in the data home shared by every process. It holds what spans corpora or belongs to the user, never corpus content. It is not exported or snapshotted.

| Table | Primary key | Holds | Columns storage defines (owner defines the rest) |
|---|---|---|---|
| `registry_meta` | `key` | Schema version, `min_compatible_version`, `created_at` | Storage |
| `corpora` | `corpus_uid` | One row per corpus | `corpus_id` (unique), `path`, `location_kind` (`home`, `external`), `state` (`active`, `deleting`, `missing`), `created_at`, `registered_at`. Spec 07 adds lifecycle columns by migration |
| `profiles` | `name` | Named subscription profiles (D-024) | `body_json`, `updated_at`. Content: spec 07 |
| `linked_groups`, `linked_group_members` | `group_id`; (`group_id`, `corpus_uid`) | Linked groups (D-032) | `name` (unique), `body_json`; index on `corpus_uid`. Content: spec 07 |
| `link_suggestions` | `pair_key` | Link advisor findings per pair of corpora (spec 07, sections 4 and 12.6) | `state`, `created_at`, `updated_at`, `body_json`. Content: spec 07 |
| `worker_leases` | `corpus_uid` | Election state (section 12). A row is never deleted while its corpus exists (STO-196) | `holder_id` (null when free), `pid`, `host`, `process_started_at`, `holder_kind` (`server` for an MCP server process, `worker` for the worker loop started by `retrellys worker`), `generation` (never reset, never decreases), `acquired_at`, `heartbeat_at`, `holds_os_lock`, `yield_requested` |
| `rulings`, `ruling_members` | `ruling_id`; (`ruling_id`, `text_sha256`) | User-scope rulings (CFL-134) | As section 5; index on `text_sha256` |
| `conflict_observations`, `pair_verdicts` | `conflict_id`; as section 5 | Observations whose `corpora` list has several corpora; verdicts for cross-corpus pairs | As section 5 |
| `pending_approvals` | `approval_id` (master section 5) | MST-133 | `kind` (`tool_call`, `consent`, `cloud_permission`, `download`; OPS-088, OPS-089), `tool`, `parameters_json`, `summary`, `requested_at`, `requested_by`, `state` (`pending`, `approved`, `denied`, `expired`, `done`, `failed`), `decided_at`, `decided_by`, `result_json` |
| `budget_reservations` | (`job_id`, `budget_id`) | One reservation of a job against one budget row (OPS-042) | `reserved_usd`, `items`, `created_at` |
| `audit_events`, `spend_ledger`, `budgets`, `snapshots` | `event_id`, `entry_id`, `budget_id`, `snapshot_id` | Audit trail, cost ledger, caps, snapshot catalogue (D-040) | Storage defines the key and `body_json`. Spec 13, section 2 defines the typed columns (`at`, `action`, `corpus_uid`, `cost_usd`, `rev`, `updated_at` and others) and their indexes, and adds them in the migration that creates each table. They sit here because they span corpora and must outlive a corpus restore |

| ID | Requirement |
|---|---|
| STO-030 | Every registry write is a `BEGIN IMMEDIATE` transaction that commits within 100 ms `[CAL]` of its first statement (lock wait excluded), with no computation or I/O inside; a longer one is logged at warning with the statement name. Storage checks that an owner's `body_json` is valid JSON; the owning spec's code validates its content. |
| STO-032 | `pending_approvals` changes state only by compare-and-set (`UPDATE ... WHERE approval_id = ? AND state = 'pending'`), so two approvals of one request cannot both succeed. A request may also move from `pending` to `failed` when its job is cancelled or gone or its corpus is deleted. Expiry is derived on read from `requested_at` and `data.approvals.ttl_hours`; the stored state `expired` is written only by the writers OPS-084 names. `budgets.period_key` may be `YYYY-MM`, `YYYY-MM-DD` (OPS-041) or `total`. |
| STO-033 | `rediscover_corpora()` re-registers every directory under `corpora/` that holds a valid `corpus.db`, so a lost registry costs profiles, groups and user rulings but not corpora. External paths cannot be found and are listed as lost. A directory whose `corpus_uid` is registered or whose `corpus_id` is taken is not registered; it is listed as `duplicate_uid` or `id_clash`, and the user can register it with `as_id` (STO-015). |
| STO-034 | With a read-only registry a process still answers queries; it cannot take a lease or write approvals and reports `STO_REGISTRY_READONLY`. |

## 4. Corpus database: connections and transactions

| Setting | Value | Reason |
|---|---|---|
| `journal_mode` | `WAL` (persistent) | Readers and the writer do not block each other (research 04, section 9.1). Three writer and three reader processes ran with zero errors on Windows `[LIT]` (research 04, section 11.1) |
| `synchronous` | `NORMAL` (`data.sqlite.synchronous`) | In WAL a power cut can lose the last commits but not corrupt (research 04, section 9.1). The next sync redoes lost work (ING-030) and jobs resume at their checkpoint |
| `busy_timeout` | 30,000 ms (`data.sqlite.busy_timeout_ms`) | The measured run used 30 s `[LIT]` (research 04, section 9.1) |
| `checkpoint_fullfsync` | `ON` on macOS; not set elsewhere | On macOS `fsync` does not flush the drive's cache and `F_FULLFSYNC` does. In WAL with `synchronous = NORMAL` the cost falls on checkpoints only: measured on APFS, WAL checkpoint p50 about 8.5 ms with it on against 0.7 ms off, commit times unchanged `[LIT]` (`docs/research/benchmarks/m0-platform-measurements.md`, `checkpoint_fullfsync` on APFS) |
| `foreign_keys` | `ON` on every connection (a migration may turn it off for one script, STO-253) | Per-connection and off by default |
| `wal_autocheckpoint`, `journal_size_limit` | 1,000 pages; 64 MiB `[CAL]` | SQLite's default; the limit caps the WAL file left after a checkpoint |
| `cache_size` | 64 MiB per connection `[CAL]` | Keeps `chunks` and the keyword index hot without crowding the vector page cache |
| `auto_vacuum` | `INCREMENTAL`, set at creation | Expiry, removal and collection free pages that `incremental_vacuum` returns to the disk without a full `VACUUM` |
| `application_id` | `0x52545243` corpus, `0x52545247` registry, `0x5254524C` query log | Refuses a foreign file (STO-250) |
| `user_version` | Schema version | Section 14 |
| `query_only` | `ON` on read connections | A reader cannot write by mistake and needs no write lock |
| `secure_delete` | `FAST` on `corpus.db` and `registry.db`; `ON` on `logs/queries.db` | `FAST` zeroes deleted content in pages that are written anyway, at no extra I/O. `ON` also zeroes freed pages. With the `TRUNCATE` checkpoint of STO-272, a query-log purge or redaction leaves no deleted query text in the database file or its WAL. Neither setting erases file-system blocks (SEC-225) |

| ID | Requirement |
|---|---|
| STO-050 | The settings apply to all three databases unless a row says otherwise, and are set by one function so no connection skips them. |
| STO-051 | **Writes** are `BEGIN IMMEDIATE` with one commit. Apart from the document commit, change propagation and the swaps of STO-113 and STO-283, a write transaction commits within 1 s `[CAL]` of its first statement (lock wait excluded); a longer one is logged at warning with the statement name. A read transaction is never upgraded to a write (it fails at once with `SQLITE_BUSY_SNAPSHOT`). No write transaction spans a model call, parse, network request or file copy: file work happens first and the transaction records the result. |
| STO-052 | **Reads.** A query reads inside one deferred read transaction, so all its SELECTs see one snapshot, and reads the index epoch in that transaction (STO-152). An ordinary read transaction lasts at most `data.sqlite.read_txn_max_s` (2 s `[CAL]`) so checkpoints can finish (STO-231); repair and copy primitives are exempt. A transaction that reaches the bound is not aborted: its query finishes on its snapshot, the overrun is logged at warning with the query id, and the connection starts a new snapshot for the next query. |
| STO-053 | Exactly one process writes corpus content: the lease holder (STO-190). The exceptions, which any process may make, are: work-item leases, sweeps and acceptances (STO-169, MOD-020), where an acceptance also writes the accepted artifact, its links, its keyword row (STO-096) and the epoch raise; job enqueue and control (STO-160, STO-164); `corpus_settings` rows with their epoch raise (COR-062); no-wait writes (STO-055); and registry rows. A settings write by the escalation engine may carry `eval_records` rows of kinds `esc_state` and `esc_decision` in the same transaction (ESC-003). The job kinds `escalation_review` and `tier_probe` are spec 06's. Every write of the lease holder is fenced inside its transaction (STO-197), and a holder whose heartbeat has lapsed makes none (STO-198). |
| STO-055 | After the timeout a write retries up to 3 `[CAL]` times with a random 50 to 250 ms `[CAL]` delay, then raises `STO_DB_BUSY` (retryable). Deleting `-wal` or `-shm` is never a response to BUSY. A **no-wait write** (used by the verification mtime refresh, DAT-216) sets `busy_timeout` to 0 for its statement and gives up silently on `SQLITE_BUSY`. |
| STO-056 | Every write transaction first checks `user_version` equals the schema the code expects, else raises `STO_SCHEMA_TOO_NEW` (STO-252). A version lower than expected is refused the same way, with the same code: it means the database was not migrated (STO-253). On a write the code therefore covers any version mismatch, not only a newer database. |
| STO-060 | Change propagation (spec 01 section 9, steps 1 to 10) and the document commit of ING-003 are each one transaction: base rows, keyword rows, graph rows (DAT-072), `indexed` flags, embedding orphan marks, artifact status, deleted `llm_cache` entries whose inputs include a lost chunk (DAT-160, step 8), ledger event and epoch increase commit together or not at all. |
| STO-061 | A vector file is touched only after the transaction that changed `embeddings` has committed (section 8). Files outside the database (originals, crops) are written before the transaction that references them. Removal depends on the operation. A purge of originals deletes the files first, then the rows (STO-143): a crash between leaves a row whose file is gone, which `check_corpus` reports (STO-281, item 6) and a re-run of the purge finishes. Every other removal (a crop, an unreferenced object) happens after the transaction that stops referencing the file, so a crash leaves at worst an unreferenced file, which collection removes (STO-282). |

## 5. Corpus database: table catalogue

Conventions. `chunk_seq` is an `INTEGER PRIMARY KEY AUTOINCREMENT` on `chunks`, never reused, and is the foreign key to chunks in every table of this database; `chunk_id` appears only in `chunks` and in the polymorphic `input_id` of `derivation_links`. `body_json` holds an owner-defined JSON object. "Logical" cites where fields are defined; only physical additions are listed. Foreign keys (FK) are enforced (STO-050).

| Table | Primary key | Logical fields | Physical additions | Indexes |
|---|---|---|---|---|
| `corpus_meta` | `key` | Master 5, 7, 9.4 | Rows: `schema_version`, `min_compatible_version`, `corpus_uid`, `corpus_id`, `created_at`, `sizing_tokenizer` (name, file sha256; MST-127), `embed_assignment` (json), `embed_fingerprint` (MOD-240), `keyword_options` (json: the values of `data.keyword.split_identifiers` and `data.keyword.trigram` the keyword tables were built with, STO-097), `lease_generation` (the corpus's current lease generation, STO-197) | none |
| `index_epoch` | `id` (check `id = 1`) | MST-123 | `epoch` (starts at 1), `changed_at`, `last_reason`, `graph_generation` (starts at 0, STO-154) | none |
| `corpus_settings` | `key` | Specs 07, 12 | `value_json`, `updated_at`. The corpus configuration layer: tier, switches, `store_originals`, `history_searchable`, source roots | none |
| `root_identities` | `name` | ING-019, D-077 | `case_rule` (`fold`, `exact`), `probed` (bool), `created_at`. Kept by export, snapshot and import | none |
| `sources` | `source_id` | Spec 01 2.1 | `removed_by_user` (ING-044) | unique `canonical_uri`; `status` |
| `source_versions` | `source_version_id` | Spec 01 2.1 (incl. `processing_fingerprint`, `parse_status`, `searchable`, `original_state`, `secret_scan_mode`, `secret_rules_version`) | `ingest_state` (ING-002: `acquired`, `indexed`, `recorded`, `failed`; `discovered` lives only in checkpoints); `parse_status` also allows `no_text` (ING-153). FK `source_id` | (`source_id`, `status`); `content_sha256`; (`status`, `superseded_at`); `processing_fingerprint` where `status = 'current'` |
| `extracted_texts` | `source_version_id` | Spec 01 2.2 | `text_z` (BLOB), `compression` (`zlib`) | none |
| `originals` | `content_sha256` | Spec 01 2.2 | `has_secret`; `ref_count` is computed, not stored (STO-072) | none |
| `secret_findings` | (`source_version_id`, `char_start`, `rule_id`), so two rules matching at one offset do not collide | Spec 01 2.2, DAT-060 | none. FK `source_version_id`, deleted with the version's extracted text | `rule_id` |
| `ledger_events` | `event_id` (UUIDv7) | Spec 01 2.2 | `detail_json`. Triggers abort any `UPDATE` or `DELETE` (STO-071) | (`source_id`, `event_id`); `kind` |
| `origin_records` | `origin_id` | Spec 01 section 4 | none | `source_version_id`; `source_id` |
| `date_candidates` | `candidate_id` | Spec 01 section 3 | none | `source_version_id` |
| `chunks` | `chunk_seq` | Spec 01 2.3 | Unique `chunk_id`; `heading_path` as JSON text; `index_header` (ING-252); `indexed` (DAT-012); `token_count` (sizing tokenizer) | unique `chunk_id`; `source_id`; `text_sha256`; (`indexed`, `chunk_seq`) |
| `chunk_placements` | (`source_version_id`, `ordinal`), without rowid | Spec 01 2.3 | `chunk_seq`, `parent_seq`, `prev_seq`, `next_seq` replace the chunk id fields; `native` as JSON text (a placement field, spec 01 2.3). FK to `source_versions`, `chunks`; `table_id` and `figure_id` have no FK, so the table exists before `tables` and `figures` do | unique (`chunk_seq`, `source_version_id`); `table_id` where not null |
| `chunk_regions` | (`source_version_id`, `ordinal`, `region_no`), without rowid | Spec 01 2.3 | `region_no`. FK to `chunk_placements` | none |
| `tables` | (`source_version_id`, `table_id`) | ING-140 | `n_rows`, `n_cols`, `page`, box `x0` to `y1`, `coord_origin`, `unit`, `caption`; meaning: spec 03 | none |
| `table_cells` | (`source_version_id`, `table_id`, `row_idx`, `col_idx`), without rowid | ING-140 | `row_span`, `col_span`, `text`, `header_kind` (`none`, `column`, `row`), `page`, box. FK to `tables` | none |
| `figures` | (`source_version_id`, `figure_id`) | ING-150 | `page`, box, `coord_origin`, `unit`, `caption`, `chunk_seq` (the figure chunk), `crop_sha256`, `crop_bytes`, `crop_format` | `crop_sha256` |
| `derived_artifacts` | `artifact_id` | Spec 01 8.1 | `artifact_seq` (unique integer, never reused; STO-108). Generator record flattened: `generator_kind`, `provider`, `model`, `model_version`, `prompt_sha256`, `parameters_json`, `code_version`, `generator_fingerprint` | (`kind`, `status`); `input_fingerprint` |
| `derivation_links` | (`artifact_id`, `input_kind`, `input_id`, `role`), without rowid | Spec 01 8.1 | FK to `derived_artifacts` | (`input_kind`, `input_id`) for DAT-143 |
| `graph_nodes` | `node_id` INTEGER | Spec 04 | `node_kind`, `ref` (an `entity_id`, a `chunk_seq`, `<chunk_seq>:<ordinal>` for a sentence, or a community key; spec 04, section 8.1), `body_json` | (`node_kind`, `ref`) |
| `graph_edges` | `edge_id` INTEGER | Spec 04 | `src`, `dst`, `edge_kind`, `weight`, `chunk_seq` (null), `artifact_id` (null) | (`src`, `edge_kind`); (`dst`, `edge_kind`); `chunk_seq` |
| `chunk_fts`, `chunk_trgm` | rowid = `chunk_seq` | Section 6 | FTS5 virtual tables (the second optional) | n/a |
| `embedding_spaces` | `model_fingerprint` | MOD-240, MOD-152 | `state` (`building`, `active`, `retired`), `dim`, `db_dtype`, `fingerprint_json`, `file_name`, `file_generation`, `created_at`, `retired_at` | none |
| `embeddings` | `embedding_id` INTEGER | MOD-154 | `model_fingerprint`, `chunk_seq`, `vector` (BLOB), `index_text_sha256`, `truncated`, `embedded_at`, `orphaned_at` (null while the chunk is indexed) | unique (`model_fingerprint`, `chunk_seq`); (`model_fingerprint`, `index_text_sha256`); `orphaned_at` where not null |
| `ann_indexes` | (`model_fingerprint`, `generation`) | Section 9 | `file_name`, `rows`, `high_water_embedding_id`, `params_json`, `recall_at_10`, `state`, `built_at` | none |
| `jobs` | `job_id` | MST-090, MST-091 | Section 12 | (`state`, `priority`, `created_at`); `kind` |
| `job_checkpoints` | (`job_id`, `unit_key`), without rowid | MST-092 | `done_at`, `detail_json`. FK to `jobs` | none |
| `run_reports` | `job_id` | MST-093 | `report_json`, `created_at`. FK to `jobs` | none |
| `dead_letters` | `dead_letter_id` INTEGER | MST-042, ING-292, MOD-023 | `kind` (`document`, `work_item`, `artifact`), `subject`, `source_id`, `source_version_id`, `step`, `error_code`, `message`, `attempts`, `job_id`, `first_seen_at`, `last_seen_at`, `state` (`open`, `resolved`, `dismissed`) | unique (`kind`, `subject`, `step`); (`state`, `job_id`) |
| `work_items` | `item_id` | MOD-020, spec 09 4.1 | `job_id`, `role`, `state` (`pending`, `leased`, `accepted`, `dead`; spec 09 4.1), `attempt`, `lease_expiries`, `batch_id`, `lease_token`, `lease_expires_at`, `created_at`, `updated_at`, `payload_json` (inputs, instructions, schema, limits), `result_json`, `rejection_json`. FK to `jobs` | (`state`, `created_at`); `job_id`; `batch_id` |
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
| STO-095 | Keyword search returns `chunk_seq` and `bm25` rank; storage maps `chunk_seq` to `chunk_id` and applies SQL filters (source, `as_of`, corpus settings) through `chunks` and `chunk_placements`. Only the keyword tables (`chunk_fts`, and `chunk_trgm` when on) are recreated by `rebuild_keyword_index` (STO-283); a schema change to them is a migration that rebuilds. |
| STO-096 | **Derived artifacts in the keyword index.** An artifact of a kind spec 04 names as indexable (TIR-029, TIR-220, 9.5) has one `chunk_fts` row while its status is `valid`, under its index id (STO-108): `heading` and `body` as spec 04 builds them, the other columns empty. The row is written in the transaction that makes the artifact `valid` and deleted in the one that makes it `stale` or `tombstoned` (spec 01, section 9, steps 5 to 7). |
| STO-097 | **Changing keyword options.** `corpus_meta.keyword_options` records the values of `data.keyword.split_identifiers` and `data.keyword.trigram` the keyword tables were built with. When the lease holder starts and finds that either configured value differs, it enqueues one `rebuild_keyword_index` job (STO-283), which builds `ident` and `chunk_trgm` as configured (or drops `chunk_trgm`) and writes the new `keyword_options` in its swap transaction. Until then the old tables serve queries and new rows follow the recorded options, not the configured ones. |

## 7. Embeddings in SQLite

| ID | Requirement |
|---|---|
| STO-100 | Vectors are stored in `embeddings.vector` as little-endian values of `embedding_spaces.db_dtype`, `float16` by default (`data.vectors.db_dtype`, or `float32`; D-051), L2-normalized in float32 before the cast whatever the catalog's `normalize` field says, so the score is always cosine similarity (spec 09, section 8). Half precision halves SQLite size and is converted once when a file is built, so a vector file always equals `float32(stored value)` and a rebuild reproduces it exactly (STO-113). A vector with a non-finite value or zero norm is never stored: the chunk gets no row and the embed job records it as failed (STO-167). Published retrieval results show no loss at float16 for normalized vectors `[LIT]` (research 10, part A). |
| STO-101 | An `embedding_spaces` row exists per model fingerprint (MOD-240), with `state` `building` (a second file built beside the current one, MOD-152 step 3), `active` (the corpus's `embed` assignment, MST-076) or `retired` (MOD-152 step 6). `ensure_space` creates the first space of a corpus as `active` when `index.dense` is on and an embedder is assigned, with no coverage test, so dense search runs on partial coverage while the embed job backfills (TIR-057, D-022). From then on exactly one space is `active`; `activate_space` (STO-124) applies only to a second space that replaces it. |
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
| 160 | 8 | `seq` | Publication sequence: odd while the counters at 128 are being written, even when they are stable (STO-111) |

The vector array is `row_count` rows of `dim` float32, row `i` at `4096 + i * dim * 4`. The id array holds `capacity_rows` signed 64-bit integers at `ids_offset`; entry `i` is the `chunk_seq` of row `i`, or -1 for a tombstone. File length is `ids_offset + capacity_rows * 8`. The map from row to `chunk_id` is `chunk_seq` through `chunks`.

| ID | Requirement |
|---|---|
| STO-110 | A reader maps the file read-only, checks `magic`, `format_version`, `static_crc32`, `corpus_uid` and `fingerprint` against SQLite, and uses only `row_count` rows. A mismatch is `STO_VECTOR_FILE_INVALID`: search falls back to STO-125 and a rebuild is queued. |
| STO-111 | **Append** (lease holder only), after the `embeddings` transaction commits: write the new rows, then their ids, then publish the counters in three writes: `seq` + 1 (odd) at offset 160; one 32-byte write of `row_count`, `live_count`, `high_water` and `epoch` at offset 128; `seq` + 2 (even) at offset 160. A tombstone (STO-115) publishes `live_count` the same way. Counters are published last, so a reader never uses an unwritten row. Writes use ordinary file I/O, not the mapping. A mapped reader does **not** see the 32-byte write as one: the M0 probe saw mixed reads (some counters from before the write, some from after) on Linux, Windows and macOS, in about 0.4 to 2.4 % of reads under a tight write loop, while each 8-byte value was always whole `[LIT]` (`docs/research/benchmarks/m0-platform-measurements.md`, counter write). The reader therefore never assumes the four counters come from one write: it reads `seq`, then the four counters, then `seq` again, and uses the counters only when both `seq` reads are equal and even; otherwise it reads again, up to 100 `[CAL]` times, and then searches the SQLite rows (STO-125). A test runs the M0 counter probe with this protocol and checks that no accepted read mixes old and new counters. STO-117 keeps a wrong candidate harmless. |
| STO-112 | **Capacity.** A new generation has `capacity_rows = ceil((live rows + rows pending embedding) * (1 + data.vectors.headroom_pct / 100))`, at least 4,096 `[CAL]`; `headroom_pct` is 10 `[CAL]`. Pending rows are known from STO-105 when a job starts, so a bulk ingest allocates once. A file is never grown in place: truncating or extending a file other processes have mapped fails on Windows (research 04, section 11.4). When an append would exceed capacity the holder builds the next generation (STO-113). |
| STO-113 | **Rebuild from SQLite** `rebuild_vector_file(fingerprint)`: (1) allocate `<fp>.<g+1>.vec.tmp` in `vectors/` at the STO-112 capacity; (2) read non-orphan `embeddings` rows of the fingerprint by `embedding_id` in batches, convert to float32, write rows and ids; (3) write the header, flush, fsync; (4) rename to `<fp>.<g+1>.vec`; (5) in one transaction set `file_name` and `file_generation` and raise the epoch. The old generation is untouched. A crash before step 5 leaves a `.tmp` file or a file numbered above the current generation, which STO-116 removes. The sync uses the full flush of STO-140 (`F_FULLFSYNC` on macOS) and only orders the writes before the rename; the file is derived, so a lost write costs a rebuild (STO-110). |
| STO-114 | **Compaction** is a rebuild that copies live rows only. It runs when tombstones exceed `data.vectors.compact_tombstone_pct` (20 `[CAL]`) of `row_count`, when capacity is exhausted, and on request (spec 01 open point 2). |
| STO-115 | **Deletion.** `tombstone(chunk_seqs)` (lease holder, after the commit that unindexed them) matches them against the id array and writes -1, then lowers `live_count`. After a crash, stale ids are tombstoned at the next lease start by comparing the id array with the non-orphan `embeddings` rows of the space. |
| STO-116 | **Replacing a file under mappers.** A file is never overwritten, truncated or deleted while current; a new generation is a new name. Each search reads `embedding_spaces.file_generation` in its snapshot and, if it differs from the mapped file, maps the new one and closes the old. Any process may delete a file only when its generation is **below** the `file_generation` of its space row, as read in a committed snapshot (STO-282); a file numbered at or above it is never touched by a collector, because the file written at STO-113 step 4 is numbered above the current generation until step 5 commits. A file numbered above the current generation that no rebuild is making is the leftover of a crashed rebuild; only the lease holder removes it, at lease start (STO-190 step 6), since only the holder rebuilds. On POSIX the unlink succeeds and mappers keep their pages. On Windows it fails with a sharing error while any process maps the file; it is retried at each collection and never forced, and a leftover file costs only disk. This also avoids the crash seen adding to a mapped usearch index `[LIT]` (research 04, section 12.5, risk 7). |
| STO-117 | A reader never trusts the file alone: every candidate is confirmed by a non-orphan `embeddings` row for the same `chunk_seq` and fingerprint, and dropped otherwise. Search is therefore correct while the file lags (rows tombstoned late, a crash before the append) or, after a power cut under `synchronous = NORMAL`, runs ahead of SQLite. |
| STO-118 | A retired space's file is read-only: no appends or tombstones. The one exception is a rollback refused with `STO_SPACE_INCOMPLETE` (MOD-160): `reopen_space(fingerprint)` sets that retired space back to `building` (refused with `STO_SPACE_BUSY` while another space is `building`), the coverage embed job appends the missing rows, and `activate_space` then runs unchanged (STO-124). Vectors of two models are never in one file or one scored set (MST-121, MOD-155). |

**Exact search.** `search_dense(fingerprint, query_vector, k, allowed)`; `allowed` is an optional set of `chunk_seq` from SQL filters.

1. In the caller's read transaction read the space row and epoch; map or reuse the generation file (STO-116). With no usable file, go to step 6 over SQLite rows (STO-125).
2. L2-normalize the query as float32 (a query over the input limit was already truncated, MOD-154).
3. For blocks of `data.vectors.search_block_rows` rows (65,536 `[CAL]`) up to `row_count`: score with a matrix-vector product (BLAS, `hardware.search_threads`), set to minus infinity rows whose id is -1 or not in `allowed` (`numpy.isin`), and merge the block's best into a running top `k' = 2k + 10` `[CAL]`.
4. Score the delta (STO-120) the same way.
5. Confirm candidates against SQLite (STO-117). If fewer than `k` survive and rows were left out, repeat step 3 with `k'` doubled, up to 3 `[CAL]` times.
6. Return `(chunk_seq, score)` for the top `k`, descending.

| ID | Requirement |
|---|---|
| STO-120 | The **delta** is every non-orphan `embeddings` row of the fingerprint with `embedding_id` above the header's `high_water`, read from SQLite by index range. If it exceeds `data.vectors.delta_max_rows` (50,000 `[CAL]`) search still runs, adds the notice `STO_VECTOR_DELTA_LARGE` and asks the worker for a sync. |
| STO-121 | Exact search returns the true top `k` by cosine over all non-orphan stored vectors, so recall is 1.0 by construction `[LIT]` (research 04, section 6.2). A test compares it with a brute-force scan on random data with and without `allowed`, across an append, a tombstone and a generation swap. |
| STO-122 | Latency and memory: one query over 1,000,000 float32 vectors of 384 dimensions from a warm mapped file took 81 ms median (73 ms best) with a 1.5 GB file shared through the page cache; cost grows about linearly with rows and dimensions, about 4 GB at 1M x 1024 `[LIT]` (research 04, section 6.2). The matrix is never kept as float16 or int8 and converted per query: that measured 2.8 s and 1.1 s `[LIT]`. |
| STO-123 | A process keeps at most `hardware.max_open_vector_files` (16 `[CAL]`) files mapped and unmaps the least recently used. Each hot corpus costs `rows * dim * 4` bytes of page cache. |
| STO-124 | `activate_space(fingerprint)` replaces the `active` space with a `building` one (spec 09 calls it after the check and approval, MOD-158; the first space needs no call, STO-101). It fails with `STO_SPACE_INCOMPLETE` unless every `indexed` chunk has a non-orphan row (embedded or `truncated`). Otherwise one transaction sets it `active`, the previous space `retired`, `corpus_meta.embed_fingerprint` and `embed_assignment`, and raises the epoch. Rollback is the same call on the retired space and rebuilds nothing. `build_beside` creates the `building` row and file; `abort_build` (MOD-156) deletes them. |
| STO-125 | With no usable file (not yet built, invalid, or fewer than `data.vectors.sqlite_scan_rows`, 20,000 `[CAL]`, rows) search scores the SQLite rows directly in batches, so small corpora need no file. |

## 9. Optional approximate index

An accelerator for corpora where exact search is too slow or the matrix will not fit the page cache. It is never required and never the only copy of anything (D-031). Built at M7.

| ID | Requirement |
|---|---|
| STO-130 | It is **offered** (a notice, never built unasked) when `live_rows * dim * 4` exceeds `data.ann.offer_bytes` (6 GiB `[CAL]`, about 1.5M vectors at 1024 dimensions) or the 95th percentile of exact search over the last 100 `[CAL]` queries exceeds `data.ann.offer_p95_ms` (300 `[CAL]`). At 1M x 384 exact search takes 81 ms `[LIT]`, so it is not offered there. The build is a `cpu-heavy` job with an estimate; the reference measurement is 466 s for 1M vectors, with recall 0.69 at first settings `[LIT]` (research 04, section 6.2). |
| STO-131 | It is built from the `embeddings` rows (not the file) with usearch (Apache-2.0, optional extra `[ann]`) as an HNSW index written to `vectors/ann/<fp>.<generation>.usearch.tmp`, renamed, and registered in `ann_indexes` in one transaction. It is opened as a memory map and never added to. |
| STO-132 | **Recall check.** After the build, `data.ann.recall_samples` (200 `[CAL]`) stored vectors are queried; the approximate top 10 is compared with the exact top 10 and the mean overlap is stored as `recall_at_10`. The index is used only at `data.ann.min_recall` (0.95 `[CAL]`) or better; otherwise its state is `rejected` and the user is told the figure. |
| STO-133 | A search using it also scores the delta exactly (STO-120) and confirms candidates against SQLite (STO-117). When `allowed` keeps fewer than 5% `[CAL]` of rows it uses exact search instead. The index is rebuilt, never edited, when more than 20% `[CAL]` of its rows are stale or tombstoned. Deleting the file and its row at any time changes only speed. |

## 10. Originals, figure crops and other files

| ID | Requirement |
|---|---|
| STO-140 | **Originals store.** Object path `originals/<first two hex>/<content_sha256>`, no extension; this relative path is `storage_ref` (spec 01 open point 2). `put(stream)` writes to `tmp/` while hashing, then flushes and fully syncs the temporary file (`F_FULLFSYNC` on macOS, falling back to `fsync` where the file system refuses it; `fsync` elsewhere), `os.replace`s it into place and, on POSIX, syncs the fan-out directory, so a crash cannot leave a half-written object under its final name; an existing object is kept and the copy dropped (DAT-051). The **file retry rule**, used here, by STO-017 and by STO-253: a Windows sharing error, which occurs when another process holds the file open (research 04, section 11.3, measured with LanceDB), is retried up to 5 times `[CAL]` with random 50 to 200 ms `[CAL]` delays; whether virus scanners and indexers cause such errors is untested (open point 10 (c)). The object is the raw bytes (DAT-059); the `originals` row and `original_state = 'stored'` are written in the document transaction after the object exists (STO-061). |
| STO-142 | **Secret flag.** `originals.has_secret` is the OR of `original_has_secret` over the versions using the object (MST-125). `list_originals(exclude_secret)` lets spec 13 and 15 leave flagged objects out of an export without reading them. |
| STO-143 | **Purge** `purge_originals(content_hashes)` (called by spec 13) is a content write of the lease holder. It checks the fence (STO-197) and the heartbeat rule (STO-198) outside any write transaction, deletes the object files, then in one fenced transaction deletes their `originals` rows, sets `original_state = 'purged'`, writes `original_purged` events with `bytes_freed` and raises the epoch with reason `originals` (STO-151); after the commit it removes empty fan-out directories. A file that fails to delete keeps its row. A crash or a lost lease between the deletes and the transaction leaves rows whose files are gone; a re-run of the purge finishes them (STO-061). The pre-delete check narrows, but does not close, the window in which a holder that has just lost the lease deletes files (open point 14). It never touches `origin_records`, `extracted_texts`, `chunks` or figure crops (DAT-055, DAT-038). |
| STO-145 | **Figure crops** are files `figures/<first two hex>/<crop_sha256>`, identical crops stored once. A crop is data, not a derivation: it survives an originals purge. A file is removed when no `figures` row references it. Crops stay out of `corpus.db` so the database holds no binary media. |

## 11. Index epoch

| ID | Requirement |
|---|---|
| STO-150 | The epoch is `index_epoch.epoch`, 1 at creation, and only increases. Restore and import set it above any value the corpus held on this machine (spec 13 passes the old value). |
| STO-151 | **Raising.** `bump_epoch(reason)` runs `UPDATE index_epoch SET epoch = epoch + 1, changed_at = ?, last_reason = ?` inside the same write transaction as the change it reports, so neither can commit without the other. Every change MST-123 calls visible to queries raises it, in the same transaction, with the reason shown:

| Change | `last_reason` |
|---|---|
| A committed document (ING-297) | `document` |
| Propagation (spec 01, section 9) | `propagation` |
| An artifact becoming `valid`, or ceasing to be (`stale`, `tombstoned`), including acceptance of a work item (STO-169) and the keyword-row change that goes with it (STO-096) | `artifact` |
| An embedding batch (STO-104) | `embeddings` |
| A vector-file generation swap (STO-113) or a space activation (STO-124) | `generation` or `space` |
| A keyword index built, swapped or dropped (STO-283), or an approximate index built, dropped, or changing `ann_indexes.state` (including `rejected`; STO-131, STO-132) | `index` |
| A write to `graph_nodes` or `graph_edges`, together with the `graph_generation` increase (STO-154) | `graph` |
| A `corpus_settings` write the caller flags as affecting queries (specs 07 and 12 classify keys; CFG-038, CFG-254, COR-061) | `settings:<key>`, where `<key>` is the first flagged key of the call (COR-061) |
| An originals purge (STO-143) | `originals` |
| A relocation (STO-155) | `relocated` |
| A restore or import (STO-150) | `restore` |

A transaction that makes several of these changes raises the epoch once, with the reason of the first. |
| STO-152 | A reader reads the epoch inside its query's read transaction (STO-052). The epoch in the evidence package (MST-088) is that of the snapshot the results came from. |
| STO-153 | **Noticing.** A process keeps the epoch of its last query per corpus. At the next query, if the epoch differs, it drops what it derived from the old state: result-cache entries, a mapped vector generation if the generation changed, prepared plans, and what spec 04 lists (TIR-275). Anything derived from the graph is dropped only when the graph generation also changed (STO-154). The check is one primary-key lookup; no process polls. |
| STO-155 | **Relocation.** When a corpus's registry `path` changes while processes have it open (a restore that swaps directories, OPS-162; `set_corpus_path`), the operation's last write to the old database raises its epoch with `last_reason = 'relocated'`. A process that sees that reason re-reads the registry row, closes its connections and mapped files, and opens the corpus at the new path. A query in flight finishes on the old files. |
| STO-154 | **Graph generation.** `index_epoch.graph_generation` increases by one in every transaction that changes `graph_nodes` or `graph_edges`, together with the epoch. It lets a process keep its graph projection across epoch changes that did not touch the graph, such as each batch of an embedding backfill. It is read in the same lookup as the epoch. |

## 12. Jobs and the worker lease

**Job tables.** `jobs` holds the MST-090 fields: `job_id`, `kind`, `cost_class`, `state` (MST-091), `parameters_json`, `estimate_json`, `progress_json`, `result_json`, `created_at`, `started_at`, `finished_at`; the dead-letter count of MST-090 is computed from `dead_letters` (STO-167), not stored; and physical `priority` (integer, higher first, default 0; the names used by specs 04 and 06 are `normal` = 0 and `background` = -10, and ingestion jobs are `normal`), `not_before`, `parent_job_id`, `requested_by`, `control` (`none`, `pause`, `cancel`), `pause_reason` (`deferred` for ING-290, `consent`, `access` for COR-302, `budget` for OPS-060, `disk` for STO-288), `consent_ref` (text, null; OPS-030), `approval_id` (text, null) and `wait_for` (`cost`, `overrun`, `cloud_permission`, `download`, or null; OPS-089), `lease_holder`, `lease_generation` (set at claim, so it does not alone record every generation used; STO-190 step 3), `attempts` (claims, STO-161), `crash_resumes` (returns to `queued` by recovery only, default 0, STO-166), `error_code`, `error_message`.

| ID | Requirement |
|---|---|
| STO-160 | `enqueue(kind, parameters, cost_class, priority, estimate, not_before)` may be called by any process, is one short transaction and returns `job_id` at once (MST-035). A job whose cost class needs consent is enqueued `paused` with `pause_reason = 'consent'` and runs only after `resume`. |
| STO-161 | **Claim** (lease holder, one `BEGIN IMMEDIATE` transaction): first the fence check `SELECT 1 FROM corpus_meta WHERE key='lease_generation' AND CAST(value AS INTEGER)=:gen` (STO-197), where no row rolls back and raises `LeaseLost`; then `UPDATE jobs SET state='running', lease_holder=:me, lease_generation=:gen, started_at=COALESCE(started_at,:now), attempts=attempts+1 WHERE job_id=(SELECT job_id FROM jobs WHERE state='queued' AND (not_before IS NULL OR not_before<=:now) AND (:skip_cpu_heavy=0 OR cost_class<>'cpu-heavy') AND kind IN (:handled_kinds) ORDER BY priority DESC, created_at LIMIT 1) RETURNING *`. `:skip_cpu_heavy` is 1 when the holder has no free `cpu-heavy` slot (STO-163); `:handled_kinds` lists the job kinds the claiming process has a handler for, so a job of a kind it does not know stays `queued` for a process that does. A holder whose generation is not the stored one claims nothing. At most `data.worker.max_running_jobs` (1 `[CAL]`) jobs of one corpus run at once. |
| STO-163 | **Machine-wide limit on `cpu-heavy` jobs** (D-050). Before claiming a job whose `cost_class` is `cpu-heavy`, the holder takes a free slot: one of `data.worker.max_cpu_heavy_jobs` (1 `[CAL]`) lock files `locks/cpu-heavy-<n>.lock` in the data home, taken without waiting with the same lock library and rules as the lease (STO-193). With no free slot the job stays `queued`, the claim skips it for other classes, and `job_status` carries `STO_CPU_HEAVY_WAIT`. The slot is released when the job leaves `running` (finish, pause, preemption, lease loss) and by the operating system when the process dies. Jobs of other classes take no slot. A test runs two corpora each with a queued `cpu-heavy` job in two processes and checks that only one runs until the first finishes, then kills the running process and checks the other job starts within `election_poll_s`. |
| STO-162 | **Checkpoint** (MST-092), one `BEGIN IMMEDIATE` transaction per unit of work. First the fence check `SELECT 1 FROM corpus_meta WHERE key='lease_generation' AND CAST(value AS INTEGER)=:gen` (STO-197), then `UPDATE jobs SET progress_json=:progress WHERE job_id=:job AND state='running' AND lease_generation=:gen`; no row from either rolls back and raises `LeaseLost`. Then the unit's data, its `job_checkpoints` row (`unit_key`, such as a `source_version_id` or batch number) and the epoch raise. Units are idempotent by key, so a repeated unit changes nothing. Killing a job loses at most the unit in progress. On resume the runner skips completed `unit_key`s; checkpoints are deleted when a job `succeeds` and kept otherwise. |
| STO-164 | **Pause and cancel.** Any process may set `control`: `pause` on a `queued` or `running` job, `cancel` on a `queued`, `running` or `paused` job. A `queued` job becomes `paused` or `cancelled` at once, and a `paused` job becomes `cancelled` at once (D-058: a denial cancels the job that waits on it). For a `running` job the runner reads `control` at each checkpoint, finishes the unit, commits, and sets the state in a fenced write (STO-197). Whenever a job returns to `queued` with `control` set, by recovery (STO-166), preemption (STO-165) or release (section 12, Release), the control takes effect in the same transaction: `cancel` makes it `cancelled` with its run report (STO-168), `pause` makes it `paused`. A pause request writes its `pause_reason` together with `control` (`deferred` for a user pause, OPS-015), and the pause keeps that reason whenever it is applied. Applying a control, and any move to a final state, resets `control` to `none`. Resuming a `paused` job sets `queued`. A job in `succeeded`, `failed` or `cancelled` never changes state again. |
| STO-165 | **Preemption.** At a checkpoint, if a `queued` job of higher `priority` exists that the next claim could take (it passes the claim's filters of STO-161 with this process's slot state and handled kinds) and the corpus is at its running limit, the runner sets its job `queued` (applying a pending control, STO-164) in a fenced write (STO-197) and releases it. Ingestion outranks embedding backfill. |
| STO-166 | **Crash recovery** (`requeue_orphaned`). In the acquire step 6 transaction, after the fence raise (STO-197), a new lease holder sets every `running` job of an older `lease_generation` to `queued` and adds 1 to its `crash_resumes`. Only this recovery changes `crash_resumes`; preemption (STO-165) and resume after a pause or a claim do not. A job whose `crash_resumes` reaches `data.worker.max_crash_resumes` (3 `[CAL]`) at recovery becomes `failed` with `STO_JOB_CRASH_LOOP` instead of `queued`, so a document that kills the process cannot loop forever. A job with `control` set takes the control at once (STO-164) instead of staying `queued`: `cancel` makes it `cancelled` even at the crash limit, and `pause` makes it `paused`, with the reason the request recorded, unless the crash limit makes it `failed`. |
| STO-167 | `dead_letters` is the list across runs (MST-042, ING-292, MOD-023). A repeat failure of the same (`kind`, `subject`, `step`) updates the open row's `attempts`, `message` and `last_seen_at` instead of adding one; a later success for the subject sets `resolved`. A job's dead-letter count is the number of rows with its `job_id`, computed when read. |
| STO-168 | `run_reports` holds one JSON report per job, written in the transaction that moves the job to a final state (MST-093). Finished jobs and reports are kept `data.jobs.retention_days` (30 `[CAL]`), failed ones twice as long `[CAL]`; `purge_finished_jobs(older_than)` is a primitive for spec 13. |
| STO-169 | **Work items** (MOD-020). Any server process may, one `BEGIN IMMEDIATE` transaction each: lease a batch with `UPDATE work_items SET state='leased', batch_id=?, lease_token=?, lease_expires_at=? WHERE item_id IN (SELECT item_id FROM work_items WHERE state='pending' AND role=? ORDER BY created_at LIMIT ?) RETURNING *`; sweep expired leases (back to `pending` with `lease_expiries` + 1, or to the dead-letter list at the limit); accept or reject results. Accepting writes the artifact (spec 01), its links, its keyword row (STO-096), the item state and the epoch raise (`artifact`, STO-151) together; this is the STO-053 exception to STO-190. Only enqueueing items and the steps using accepted outputs need the worker lease. |

**The lease.** One lease per corpus, in two parts: an OS file lock on `worker.lock` (detects an exited holder at once) and a `worker_leases` registry row (detects a stalled holder and carries identity). A third piece, the **corpus fence**, lives in `corpus.db`: the row `lease_generation` of `corpus_meta` (STO-197). The registry decides who may become holder; the fence decides, inside each write transaction, whose writes `corpus.db` accepts.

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
3. Lock taken: in one registry `BEGIN IMMEDIATE` read the row. If there is no row, or `holder_id` is null (released), or `holds_os_lock = 1` (the earlier holder had the lock and lost it, so it is dead), or the heartbeat is older than the lapse time: write this `holder_id`, the new generation `g`, `holds_os_lock = 1`, `heartbeat_at` now, `yield_requested = 0`; commit; go to step 6. `g` is 1 plus the greatest of: the row's `generation` (0 with no row), the corpus's stored lease generation (STO-197) and the highest `jobs.lease_generation` (0 if none). The two corpus values are read in one read transaction before the registry transaction; if they cannot be read, release the lock, write nothing to the registry and return the error. A registry lost and rediscovered (STO-033), or restored from an older copy, therefore never reissues a number the fence or a job holds; the jobs alone are not enough, because a job keeps a number only from its claim and finished jobs are purged. Otherwise (a holder took over from a stalled one, holds no lock, and has a fresh heartbeat) release the lock and return `held_elsewhere`.
4. Lock not taken: read the row. If it is missing, or its `holder_id` is null (a process that just took the lock has not yet written the row), or the heartbeat is within the lapse time, return `held_elsewhere` (and set `yield_requested` if the caller asked to yield).
5. Heartbeat lapsed while the lock is still held (a stalled or suspended process): read the two corpus values of step 3 (if they cannot be read, write nothing to the registry and return the error), then in one `BEGIN IMMEDIATE` read the row again; if still lapsed, write this `holder_id`, the new generation `g` computed as in step 3, `holds_os_lock = 0`; commit. Otherwise return `held_elsewhere`. The stalled process is fenced by the corpus fence (STO-197), not killed. See open point 12 for what follows a clean exit of this successor.
6. As new holder: start the heartbeat thread, so the lease cannot lapse while the next transaction waits. Then, in one corpus `BEGIN IMMEDIATE` transaction, first raise the stored lease generation to `g` (STO-197; a missing row is first inserted with the highest `jobs.lease_generation`, 0 if none); if it is already `g` or higher, the transaction changes nothing and this process has lost the lease (STO-195). In the same transaction, run recovery (`requeue_orphaned`, STO-166). The process is holder in `corpus.db` once this transaction commits; until then it claims no job and makes no content write, and a `STO_DB_BUSY` failure is retried at each heartbeat interval. Then, for each space with a vector file, tombstone stale vector ids (STO-115) and delete files numbered above the current generation (STO-116); run `collect_tmp` (STO-279); run `wal_checkpoint(PASSIVE)`. A step that names something a later milestone adds does nothing until it exists (section 21).

**Heartbeat.** Every interval run `UPDATE worker_leases SET heartbeat_at=? WHERE corpus_uid=? AND holder_id=? AND generation=?`. Zero rows means the lease was taken: the holder stops as STO-195 says, at the latest at its next checkpoint. A busy registry is retried within the interval, so a stall of a few seconds costs nothing.

**Release.** On normal exit, after the current unit commits: set running jobs `queued` (paused ones stay; a pending control takes effect, STO-164) in a fenced write (STO-197), `wal_checkpoint(TRUNCATE)`, then in one registry transaction `UPDATE worker_leases SET holder_id = NULL, holds_os_lock = 0, heartbeat_at = NULL, yield_requested = 0 WHERE corpus_uid = ? AND holder_id = ? AND generation = ?`, then release the file lock. The row stays and keeps its `generation`, and the corpus fence keeps its value, so the next acquire writes a higher number. A release whose update matches no row (the lease was taken) changes nothing.

| ID | Requirement |
|---|---|
| STO-190 | Only the lease holder writes corpus content or runs that corpus's jobs (MST-032), except the writes STO-053 lists for any process, and the procedure above is the only way to become holder. A process is holder for `corpus.db` from the commit of its fence raise (step 6, STO-197) until a later holder's raise commits. |
| STO-191 | A server process tries to acquire at start, whenever it enqueues a job on a corpus, and every `election_poll_s` while jobs it could run exist. The **worker loop** (a callable that tests and a Python entry point start; the `retrellys worker` command that wraps it, MST-034, is spec 11's) competes through the same function for every corpus with queued jobs, or only for the corpora it is given (the command's `--corpus` flags). It may pass `yield`, which asks the holder to release at its next checkpoint; that holder does not re-acquire for `2 * election_poll_s` `[CAL]`. The worker loop exits after an idle period of `idle_exit_s` seconds with no runnable job (the command's `--idle-exit`), releasing cleanly, and writes the same run reports and telemetry (MST-110) as an in-process worker. |
| STO-193 | **File-lock pitfalls to avoid.** (a) Never use the library's soft-lock class, which leaves stale files after a crash. (b) `worker.lock` is only ever locked: never read, written or opened otherwise in any process (on Windows a locked range makes other handles fail to read; on POSIX closing any handle can drop some kinds of lock). The M0 tests confirmed the lock behaviours of this requirement on Windows, macOS and Linux. Identity lives in the registry row. (c) One lock object per corpus per process, shared by all threads and configured to be usable from any thread. (d) Never depend on the lock file being deleted; leave it, and ignore a failed removal on release. (e) Never delete or replace a file another process may have open (hence generation-numbered vector files, STO-116). (f) Never rely on the lock over a network share (STO-013). A test runs three processes racing to acquire, release and re-acquire in a loop and checks that two never hold the lease at once. |
| STO-194 | A running job survives the exit of every process: it stays `running` until a new holder recovers it (STO-166). Storage returns `heartbeat_age` and the holder for a corpus so spec 13's `job_status` can show it, and the notice `STO_NO_WORKER` when no holder exists (no row, a null `holder_id`, or a lapsed heartbeat). |
| STO-195 | `LeaseLost` is an internal exception of storage: never a catalogue code (STO-287) and never a tool result. A holder that finds `LeaseLost` by any route (fence check, heartbeat, step 6, STO-198 renewal) rolls back, stops its heartbeat, runs the Release registry update (which changes nothing if the row is no longer its own), releases `worker.lock`, logs at warning and starts no new unit. Once a successor's fence raise (STO-197) has committed, every lease-carrying write of the old holder changes nothing. A write transaction the old holder began before that holds the corpus write lock, so it commits before the successor's raise or not at all, and the successor's recovery then returns its job to `queued` (STO-166) to resume after the committed unit. A test stalls a holder (a) between units: a second process takes over and finishes the job, and the test resumes the first; (b) inside a unit's write transaction: the second process takes the registry lease (step 5), the test resumes the first, whose unit commits before the successor's raise and whose next write raises `LeaseLost`, and the successor's step 6 then commits and it finishes the job. In both cases the test checks that the first commits no row to `jobs`, `job_checkpoints`, `run_reports` or any content table after the successor's raise, appends nothing to a vector file, and that every unit of the job committed exactly once. A further test checks that a resumed stale holder that first meets the fence frees `worker.lock`. |
| STO-196 | **The generation never repeats for a corpus.** `worker_leases.generation` and the stored lease generation (STO-197) only increase: acquire (STO-190, steps 3 and 5) writes a number above the registry row's, the stored one and any job's, release keeps both numbers, and the row is deleted only with the corpus (STO-017). A test runs holder A, stalls it, lets B take over (generation 2) and exit cleanly, kills A (or resumes it until it frees the lock, M1), lets C acquire, checks that C's generation is 3, and that a checkpoint with a generation 1 or 2 token changes no row. A second test uses holders up to generation 5, leaves no job holding a number, deletes the corpus's `worker_leases` row as a lost registry would, acquires again and checks that the new generation is 6. |
| STO-197 | **Corpus fence.** `corpus_meta` holds the row `lease_generation`; its `value` column holds the decimal integer of the corpus's current lease generation. The base corpus migration inserts it with `0`; a database that lacks it gets it at step 6 (STO-190). It only increases. Restore and import `replace` (OPS-161, OPS-168) set the new database's `lease_generation` to the restoring process's own generation before the switch, so a restored file never lowers the fence. A new holder raises it as the first write of acquire step 6 with `UPDATE corpus_meta SET value=:gen WHERE key='lease_generation' AND CAST(value AS INTEGER)<:gen`, in the same transaction as recovery (STO-166). Every **lease-carrying write** runs the **fence check** `SELECT 1 FROM corpus_meta WHERE key='lease_generation' AND CAST(value AS INTEGER)=:gen` inside its own `BEGIN IMMEDIATE` transaction, after the version check (STO-056) and before any other statement; no row rolls the transaction back, changes nothing, logs at warning with the write's generation and the stored one (STO-289), and raises `LeaseLost` (STO-195). The lease-carrying writes are: the claim (STO-161); the checkpoint (STO-162); a job's final state written by the runner (STO-168), including a retry of a `finish` that failed; requeue at preemption (STO-165) and at release; pause and cancel applied by the runner (STO-164); every change to a job's `state`, `progress_json`, `pause_reason` or `control` that the runner writes (including pauses for `disk`, `budget`, `consent` and `access`); and every content write of the holder (STO-053), including the row transaction of an originals purge, which also checks the fence before it deletes files (STO-143). The writes STO-053 allows any process carry no lease and no fence check. A test gives each lease-carrying write a generation below the stored one and checks that it changes no row and raises `LeaseLost`. The restore and import clause arrives with restore in M1 and is tested there (OPS-163; section 21): a snapshot taken under an earlier holder is restored, and the restored database's fence equals the restoring process's generation. |
| STO-198 | **A lapsed holder makes no write.** A holder whose own last successful heartbeat is older than `data.worker.lapse_s` minus `data.worker.heartbeat_s` (50 s at the defaults; the one-interval margin is `[CAL]`) does not treat itself as holder. The age is the current UTC wall-clock time minus the `heartbeat_at` value this process last wrote successfully, the same clock other processes use for the lapse test (step 4), so a laptop sleep counts. Before its next claim, content write or file write (a vector append or tombstone, STO-111 and STO-115; a vector-file rebuild or the removal of a leftover generation, STO-113 and STO-116; an originals deletion, STO-143) it runs the heartbeat update itself, outside any write transaction, proceeds only if that update matches its row, and otherwise raises `LeaseLost` and writes nothing. A lease check that re-reads the registry row never counts a row whose `heartbeat_at` is that old as confirmation. The fence (STO-197) still decides every database write. For file writes this rule narrows, but does not close, the window in which a holder that has just lost the lease writes: the check and the file write are separate steps (open point 14). A test stops a holder's heartbeat thread past that age and checks that its next content write renews the heartbeat and proceeds when no successor exists, and raises `LeaseLost` with nothing written once a successor has acquired; another moves the wall clock forward past the age without a heartbeat and checks that the next content write renews first. |

## 13. Multi-process rules

| ID | Requirement |
|---|---|
| STO-230 | Any number of processes may read a corpus at once, including while a writer commits. A reader sees the last committed snapshot, is not blocked by the lease holder `[LIT]` (research 04, section 9.1) and never waits for a worker to be idle. Readers and the holder may map the same vector file; only the holder writes to it, by appending and tombstoning (STO-111, STO-115). |
| STO-231 | **WAL checkpoints.** SQLite runs its passive checkpoint at 1,000 pages. The lease holder also runs `wal_checkpoint(PASSIVE)` after each job and at idle, and `wal_checkpoint(TRUNCATE)` at idle, at release, and when the WAL exceeds `data.sqlite.wal_truncate_bytes` (256 MiB `[CAL]`); a TRUNCATE blocked by a reader is retried at the next tick. The risk is checkpoint starvation, where overlapping readers let the WAL grow without bound `[LIT]` (research 04, section 9.1, risk 9). The defence is short read transactions (STO-052) and these checkpoints; WAL size appears in disk usage (STO-301). |
| STO-233 | Several processes may write the registry, job rows, job control, work items and approvals at once, each briefly and with retry (STO-055). Measured: 3 writer and 3 reader processes, 30,000 of 30,000 rows, zero errors, 10.5 s on Windows 11 `[LIT]` (research 04, sections 9.1, 11.1); and on the development Mac, 3 writers of 30,000 rows each with 3 readers, 77.6 s, zero errors `[LIT]` (`docs/research/benchmarks/m0-platform-measurements.md`, concurrent writers and readers). |
| STO-234 | **Network and synced folders** are unsupported: refused or warned per STO-013, because the shared-memory `-shm` file needs one host `[LIT]` (research 04, section 9.1). Copying a live corpus directory by hand is also unsupported; use `copy_consistent` (STO-300) or spec 13's export and snapshot. |
| STO-235 | **Open-file limit** (D-102). At start, the server process, the worker loop and the CLI raise their soft limit on open files to the hard limit, capped at the system's per-process maximum (on macOS `kern.maxfilesperproc`). A host started from the macOS Dock gives its child processes a soft limit of 256 `[LIT]` (measured with `launchctl limit maxfiles` on the development Mac, `docs/prompts/macos-move-audit.md` section 4, T3), which several open corpora with their WAL files, mapped vector files and lock files can exhaust. A refused raise is logged at warning and is not an error. Windows has no such limit for these handles and the step does nothing there. |

## 14. Migrations (MST-120)

| ID | Requirement |
|---|---|
| STO-250 | A database is ours when `application_id` matches. A file with another value, or none and with tables, raises `STO_NOT_OUR_DB` and is never modified. An empty file is initialized. |
| STO-251 | Migrations are numbered scripts, `storage/migrations/<db>/NNNN_<name>.sql` (or `.py` where data must be rewritten), `<db>` being `corpus`, `registry` or `querylog`, from 0001, applied in order. `user_version` is the highest applied number and `schema_migrations` lists each with the script's SHA-256. Forward-only: no down scripts, and an applied script is never edited. The registry and query log use the same runner and rules. Beside the declarations of STO-252 (additive) and STO-255 (rebuilds), a script's header may declare `-- foreign_keys: off`; a script that rebuilds a table other tables reference (create the new table, copy, drop the old one, rename) declares it, because dropping a referenced table with foreign keys on deletes or refuses the children. The runner handles it as STO-253 step 4 says. |
| STO-252 | **Older plugin, newer database.** If `user_version` exceeds the highest migration the code knows: when `min_compatible_version` (a row in `corpus_meta` and the other databases' meta tables) is not above the code's highest, the database opens read-only with the notice `STO_SCHEMA_NEWER_READONLY`; otherwise it is refused with `STO_SCHEMA_TOO_NEW` (not retryable; hint: update the plugin). Nothing is written. A migration sets `min_compatible_version` to its own number unless it declares itself additive (new tables, columns or indexes only). |
| STO-253 | **Newer plugin, older database**, applied automatically when the database is opened for writing (a read-only open never migrates). (1) Take the `migrate.lock` beside the database (section 2), waiting up to 60 s `[CAL]`; another process may have migrated, so re-read `user_version` and stop if current. (2) Check free space of at least 1.2 `[CAL]` times the database size, else `STO_MIGRATION_NO_SPACE`. (3) Copy the database file with the SQLite backup interface to `migrations-backup/corpus.db.v<from>.bak` (registry: `<data home>/backups/registry.db.v<from>.bak`; query log: `<data home>/backups/queries.db.v<from>.bak`); storage makes this copy itself, and spec 13 lists it among the corpus's snapshots with `kind = migration`. The copy goes to a temporary file `<final name>.tmp` beside the final name, which the step first removes if an earlier attempt left it (a killed copy leaves a partial file; removal uses the file retry rule, STO-140); after the copy the temporary file is synced and renamed to the final name. SQLite's backup errors do not say which side failed, so an error during the copy is reported as `STO_MIGRATION_NO_SPACE` when the disk is full and otherwise as `STO_MIGRATION_FAILED` naming the backup file; it becomes `STO_DB_CORRUPT` (STO-288) only if a `PRAGMA quick_check` of the source then fails. A leftover temporary file that cannot be removed is `STO_MIGRATION_FAILED` naming it. The source is unchanged in every case. (4) Run each pending script in its own transaction that also sets `user_version` and writes `schema_migrations`. For a script that declares `-- foreign_keys: off` (STO-251) the runner sets `PRAGMA foreign_keys = OFF` before `BEGIN` (the pragma has no effect inside a transaction), runs `PRAGMA foreign_key_check` before `COMMIT`, rolls back with `STO_MIGRATION_FAILED` naming the first violation if it returns any row, and sets `foreign_keys = ON` again after the commit or rollback. (5) Log counts at info and keep the newest `data.migrations.keep_backups` (2 `[CAL]`) copies. A failing script rolls back to the last good version and raises `STO_MIGRATION_FAILED` naming it; the copy stays. Tests: a partial temporary backup file left by a killed attempt is replaced and the migration succeeds; a fixture script that rebuilds a referenced table holding child rows succeeds with the child rows kept, and one that leaves a dangling reference is refused. |
| STO-255 | A migration that changes a virtual table (`chunk_fts`) states whether it rebuilds it. A rebuild is enqueued as a job, never run in the opening transaction, and lexical search reports itself unavailable until it ends. |
| STO-257 | Each migration has a test that builds the previous schema with representative rows, applies the migration and checks the rows and `integrity_check`. A bundle newer than the code is refused by spec 13 before it reaches storage (MST-122). |

## 15. Query-log database (storage rules only)

`logs/queries.db` is one WAL file for all corpora. Spec 14 owns its tables, fields and retention.

| ID | Requirement |
|---|---|
| STO-270 | It is never part of a corpus directory, snapshot or export (D-018), has no foreign keys to other databases, and refers to corpora by `corpus_uid` and to evidence by `chunk_id` and `source_version_id`, never `chunk_seq`, so rows survive a rebuild or import. Deleting the file loses only history. |
| STO-271 | It has many writers. Entries from one query are buffered and written in one transaction at its end with `data.querylog.busy_timeout_ms` (250 `[CAL]`); on busy it retries once, then drops the entry and counts the drop. A log failure never fails or slows a query. |
| STO-272 | Retention, purge and redaction (`DELETE`, and the `UPDATE` that sets `query_text` to null in EVL-010 `redact_text`) are followed by `incremental_vacuum` (`auto_vacuum = INCREMENTAL` at creation) and then `wal_checkpoint(TRUNCATE)`, because WAL frames keep old page images until a truncating checkpoint. A checkpoint blocked by a reader is retried at the next tick and the purge report says `wal_pending` until it succeeds. Combined with `secure_delete = ON` (section 4), no deleted query text then remains in the database file or its WAL (SEC-225 covers file-system blocks). |
## 16. Consistency and repair primitives

Spec 13's `doctor` calls these. Each returns a structured report and takes `dry_run` (default true) where it can change anything.

| ID | Requirement |
|---|---|
| STO-279 | `collect_tmp(apply)` deletes files in `<data home>/tmp/`, in each corpus's `tmp/`, and `*.tmp` files in `vectors/` and `vectors/ann/`, that are older than `data.tmp.max_age_hours` (24 `[CAL]`). It is the part of STO-282 that M0 needs (STO-190 step 6), and STO-282 calls it. It reports files and bytes removed and deletes nothing else. |
| STO-280 | `check_data_home()`: the registry opens; each registered path exists and holds a `corpus.db` with the right `corpus_uid`; unregistered directories (STO-017); leftover `*.tmp`; `application_id` and `user_version` of each database. |
| STO-281 | `check_corpus(level)`. `quick`: `PRAGMA quick_check`, `application_id`, schema version. `full` adds `PRAGMA integrity_check`, `foreign_key_check` and the following, each reporting a count and up to 20 `[CAL]` examples: (1) placements whose chunk text differs from the extracted text (DAT-010), examining every placement, not a sample (open point 13); (2) `indexed` chunks without a keyword row, and `count(*)` of `chunk_fts` against indexed chunks; (3) unindexed chunks present in an index; (4) chunks with no placement in a retained version (DAT-011); (5) vector-file ids without a non-orphan row, non-orphan rows missing from file and delta, a header that disagrees with SQLite (STO-110); (6) `originals` rows without a file and files without a row; (7) the same for figure crops; (8) the audit of DAT-170; (9) `running` jobs with no live lease. |
| STO-282 | `collect_orphans(apply)` deletes: the files of `collect_tmp` (STO-279); vector generations numbered below the current generation of their space (STO-116; files at or above it are never deleted here); unreferenced originals and crops; `embeddings` rows past the grace (STO-103); chunks with no placement in a retained version; then runs `incremental_vacuum`. It reports bytes freed per category, deletes only what a check has classed as unreferenced, and never touches `ledger_events`, `origin_records` or `extracted_texts`. |
| STO-283 | `rebuild_keyword_index()` is a job under the lease. It creates `chunk_fts_new` (and `chunk_trgm_new` when `data.keyword.trigram` is true), fills them in batches from `chunks` and the valid `context_prefix` artifacts (MST-064; identifiers split per STO-092 when `data.keyword.split_identifiers` is true) and, in one transaction, drops the old tables (including `chunk_trgm` when the key is now false), renames the new ones, writes `corpus_meta.keyword_options` (STO-097) and raises the epoch. Queries use the old table until then. No content job runs meanwhile, because the holder is running it. |
| STO-284 | `rebuild_vector_file(fingerprint)` (STO-113) and `rebuild_derived(corpus)`, which runs STO-283, rebuilds every vector file and drops all approximate indexes; afterwards search returns the same results as before (STO-001). If `embeddings` itself is damaged the only remedy is a job that re-embeds every `indexed` chunk, reusing rows through STO-102. |
| STO-286 | A repair that finds loss in a base table invents nothing: it reports the damage and offers restore from a snapshot (spec 13). The primitives change only derived structures and unreferenced files. |
| STO-287 | **Error codes.** Every code of storage is in the table below with `retryable` and `hint` (MST-100). A notice is returned beside a result and fails nothing. |
| STO-288 | **Disk full and corruption.** A write that fails with `SQLITE_FULL` or an operating-system out-of-space error rolls back, raises `STO_DISK_FULL` and leaves the database intact; a job in progress is paused with `pause_reason = 'disk'` and does not retry until `resume`. `SQLITE_CORRUPT` or `SQLITE_NOTADB` on a corpus database raises `STO_DB_CORRUPT` for that corpus, writes nothing to it, and points to `doctor` and snapshot restore (STO-286). Neither is retried automatically. |
| STO-289 | **Logging.** Storage logs at info: lease acquired (corpus, `holder_id`, generation), released, taken over (old and new generation), yielded. At debug: each epoch raise, with `corpus_uid`, new epoch and reason. At warning: a lost lease, and a fence refusal with the write's generation and the stored one (STO-197), a write transaction over its bound (STO-030, STO-051), a read transaction over its bound (STO-052), `STO_DB_BUSY`, a failed file removal. At error: `STO_DB_CORRUPT`, `STO_DISK_FULL`, `STO_MIGRATION_FAILED`. No log line holds document or query text. |

| Code | Kind | Retryable | Hint |
|---|---|---|---|
| `STO_SQLITE_UNSUITABLE` | error | no | Use the uv-managed Python (STO-002) |
| `STO_PATH_NETWORK` | error | no | Choose a local directory (STO-013) |
| `STO_PATH_SYNCED` | error | no | Choose a folder outside cloud sync, or set `data.allow_unsafe_paths` |
| `STO_PATH_MAYBE_SYNCED` | notice | no | If this folder is synced (for example by iCloud Desktop and Documents), move the corpus; otherwise set `data.allow_unsafe_paths` (STO-012) |
| `STO_CPU_HEAVY_WAIT` | notice | no | Another `cpu-heavy` job is running; this one starts when a slot frees, or raise `data.worker.max_cpu_heavy_jobs` (STO-163) |
| `STO_CORPUS_DUPLICATE_UID` | error | no | The corpus is already registered under another id |
| `STO_CORPUS_PATH_MISSING` | notice | no | Restore the directory or register the new path |
| `STO_REGISTRY_READONLY` | error | no | Make `registry.db` writable, or restart |
| `STO_DB_BUSY` | error | yes | Retry; another process holds the write lock |
| `STO_SCHEMA_TOO_NEW` | error | no | Update the plugin, or reopen the database for writing so its migrations run (STO-056) |
| `STO_SCHEMA_NEWER_READONLY` | notice | no | Update the plugin to write |
| `STO_NOT_OUR_DB` | error | no | The file is not a RetrellysRAG database; it was not changed |
| `STO_MIGRATION_NO_SPACE` | error | yes | Free disk space, then open again |
| `STO_MIGRATION_FAILED` | error | no | The pre-migration copy is kept; run `doctor` or restore it |
| `STO_VECTOR_FILE_INVALID` | notice | no | Search fell back to SQLite; a rebuild is queued |
| `STO_VECTOR_DELTA_LARGE` | notice | no | A sync is requested; no action needed |
| `STO_SPACE_INCOMPLETE` | error | yes | Wait for the embed job to cover every chunk, then activate again |
| `STO_SPACE_BUSY` | error | yes | Let the current embedding build finish or abort it, then roll back (STO-118) |
| `STO_JOB_CRASH_LOOP` | error | no | Read the dead-letter list for the document that stops the worker |
| `STO_NO_WORKER` | notice | no | Start a session on the corpus or run `retrellys worker` |
| `STO_DISK_FULL` | error | yes | Free disk space, then resume the job |
| `STO_DB_CORRUPT` | error | no | Run `doctor`; restore from a snapshot if it reports loss |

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
| `VectorIndex` | `ensure_space`, `add(rows)`, `find_vector`, `copy_vector`, `get_vectors`, `orphan`, `tombstone`, `search_dense(fingerprint, vector, k, allowed)`, `coverage`, `build_beside`, `activate_space`, `reopen_space`, `abort_build`, `delete_space`, `rebuild`, `compact` | `embeddings` plus mapped file | LanceDB, pgvector, Qdrant |
| `ApproxIndex` | `offer`, `build`, `check_recall`, `search`, `drop` | usearch (optional) | LanceDB |
| `OriginalsStore` | `put(stream)`, `open(hash)`, `exists`, `purge(hashes)`, `list(exclude_secret)`, `usage` | Directory | Object storage |
| `JobQueue` | `enqueue`, `claim_next`, `checkpoint`, `set_control`, `finish`, `requeue_orphaned`, `list`, `get`, `dead_letters`, `purge_finished`; work items: `add_items`, `lease_batch`, `sweep_expired`, `accept`, `reject`, `counts` | Corpus tables | Server queue |
| `WorkerLease` | `try_acquire`, `heartbeat`, `release`, `status`, `request_yield` | `filelock` plus registry row | Server advisory lock |
| `GraphStore` | `add_nodes`, `add_edges`, `remove_for_chunks`, `neighbors`, `edges_iter`, `project_csr` | Corpus tables | LadybugDB (optional extra) |
| `Maintenance` and `Migrator` | `check_data_home`, `check_corpus`, `collect_orphans`, `rebuild_*`; `current_version`, `pending`, `migrate`, `backup` | In-house | none |

| ID | Requirement |
|---|---|
| STO-320 | (Delivered in parts, section 21: each `Protocol` and its contract suite arrive with its first implementation.) The `Protocol`s live in `retrellysrag.storage` with type annotations, and callers import only from it. Each has a contract test suite every implementation must pass. Return values are the dataclasses of `retrellysrag.model`, never `sqlite3.Row`, a NumPy array or a third-party type (MST-041); search methods return `(chunk_seq, score)` pairs that `CorpusStore` resolves to `chunk_id`. |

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
| STO-340 | Each `[CAL]` figure has a benchmark in the M1 plan, run on the reference configuration, that reports the measured value beside it. A result more than 50% `[CAL]` worse than the figure is raised at the plan review and the figure here is revised. The exact path is the default at every size up to 1M chunks of at most 768 dimensions (research 04, section 12.1). |

## 20. Configuration keys

All under `data` or `hardware` (spec 12 compiles them). Cross-key rule (CFG-103): `data.worker.lapse_s` is at least 3 `[CAL]` times `data.worker.heartbeat_s`; a write or layer that breaks it is refused with `CFG_VALUE_INVALID` (CFG-121), because a lapse time at or below the heartbeat interval leaves STO-198 a zero or negative margin, and a small multiple lets a short registry stall hand the lease over.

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
| `data.worker.max_cpu_heavy_jobs` | int | 1 `[CAL]` | Running `cpu-heavy` jobs across the data home (STO-163) |
| `data.worker.max_crash_resumes` | int | 3 `[CAL]` | Crash recoveries before a job fails |
| `data.jobs.retention_days` | int | 30 `[CAL]` | Finished jobs and reports kept |
| `data.migrations.keep_backups` | int | 2 `[CAL]` | Pre-migration copies kept per database |
| `data.tmp.max_age_hours` | int | 24 `[CAL]` | Age after which a `tmp/` file may be collected (STO-279) |
| `data.check.sample_pct` | int | 5 `[CAL]` | Share of placements sampled by a non-full check |
| `data.querylog.busy_timeout_ms` | int | 250 `[CAL]` | Query-log write wait |
| `hardware.search_threads` | int | 0 (automatic: physical cores, at most 4) `[CAL]` | BLAS threads for vector search. Model inference uses `hardware.threads` and `hardware.background_threads` (MOD-054) |
| `hardware.max_open_vector_files` | int | 16 `[CAL]` | Mapped vector files per process |

### 19.1 Follow-ups from the M0 review (M1)

Deferred by the owner on 2026-11-21 from the M0 review (`docs/plans/reviews/m0-audit.md`); each design is set out in the open point it closes.

| ID | Requirement |
|---|---|
| STO-341 | **Reopen after a crash on Windows** (open point 10 (c)). The first open of a database after a process holding it was killed retries an open that fails with a disk I/O or sharing error under STO-140's file retry rule before reporting an error. Test: on Windows, kill a process mid-write and open the database at once; the open succeeds within the retry budget. |
| STO-342 | **A lease after a takeover from a stalled holder** (open point 12). Release writes `worker_leases.released_at` (UTC). At acquire step 4, a row whose `holder_id` is null and whose `released_at` is older than `lapse_s` while `worker.lock` is still held proceeds as step 5, whose transaction re-checks that the row is still released and still that old. Test: A stalls holding the lock, B takes over and exits cleanly, and C acquires once `released_at` is older than the lapse time. |
| STO-343 | **File writes of a superseded holder** (open point 14). The originals purge and the vector-file writes (STO-111, STO-113, STO-115, STO-116) close or bound the check-then-act window that open point 14 describes, by the design M1's plan settles there. Test: a holder stalled between its fence check and the file write, resumed after a successor commits, leaves no file the successor references deleted or overwritten. |

## 21. Milestones (D-041) and needs from other specs

Rule: a requirement arrives no later than the first milestone that uses it. A requirement that names something of a later milestone (a step of STO-190, an item of STO-060 or STO-281, a trigger in STO-151) does nothing for that item until it exists, and the item's own milestone tests it. Every table of sections 3 to 5 and every `STO` requirement is in exactly one row, at the milestone where its first part arrives (STO-151, STO-153 and STO-320 arrive in parts).

| Milestone | Tables | Requirements and primitives |
|---|---|---|
| M0 | Registry: `registry_meta`, `corpora`, `worker_leases`, `pending_approvals` (the table only; its rules, STO-032, are M1; D-102). Corpus: `corpus_meta`, `index_epoch`, `sources`, `source_versions` (with its scan and `no_text` columns), `extracted_texts`, `originals`, `ledger_events`, `origin_records`, `date_candidates`, `chunks`, `chunk_placements`, `chunk_regions`, `derived_artifacts`, `derivation_links`, `jobs`, `job_checkpoints`, `run_reports`, `dead_letters`, `schema_migrations`. Query log: file rules only | STO-001 to STO-019; STO-030, STO-033, STO-034; STO-050 to STO-061; STO-071, STO-072, STO-075; originals store (STO-140 to STO-143); epoch (STO-150 to STO-152; reasons of M0 features); jobs (STO-160 to STO-168); the lease and the worker loop as a callable and Python entry point, not the `retrellys worker` command (spec 11, M1), (STO-190 to STO-196); multi-process rules (STO-230 to STO-234); the open-file limit (STO-235); the corpus fence and the lapsed-holder rule (STO-197, STO-198); migrations (STO-250 to STO-257); query-log rules (STO-270 to STO-272); checks and repair (STO-279 to STO-281, STO-286 to STO-289; STO-281 checks only what exists); `copy_consistent` (STO-300); the `Protocol`s `Registry`, `CorpusStore`, `OriginalsStore`, `JobQueue` (without work items), `WorkerLease`, `Maintenance` and `Migrator` (STO-320, first part) |
| M1 | Registry: `profiles`, `audit_events`, `snapshots`. Corpus: `corpus_settings`, `root_identities`, `tables`, `table_cells`, `secret_findings`, `chunk_fts`, `chunk_trgm` (optional), `embedding_spaces`, `embeddings`, `result_cache`, `golden_queries`, `golden_entries`, `eval_records`; the `evals/` directory | STO-032; keyword index (STO-090 to STO-097); embeddings and vector files (STO-073, STO-100 to STO-123, STO-125); STO-153 (first part); relocation (STO-155); orphan collection and rebuilds (STO-282 to STO-284); STO-301, STO-302; STO-340; `KeywordIndex` and `VectorIndex` (without `build_beside`, `activate_space`, `abort_build`) |
| M2 | Registry and corpus: `conflict_observations`, `rulings`, `ruling_members`, `pair_verdicts` | STO-076 |
| M3 | none | STO-124 and `build_beside`, `abort_build`, retire and rollback (`reopen_space`, STO-118) |
| M4 | Corpus: `work_items`, `llm_cache`, `llm_cache_inputs`. Registry: `spend_ledger`, `budgets` | STO-169; the work-item methods of `JobQueue` |
| M5 | Corpus: `graph_nodes`, `graph_edges`. Registry: `linked_groups`, `linked_group_members`, `link_suggestions` | STO-154; `GraphStore`; the `graph` reason of STO-151 |
| M6 | Additions to the graph tables by migration (entity merging, communities, reports); no new table | none |
| M7 | `figures`, `ann_indexes` | STO-145 (figure crops); the approximate index (STO-130 to STO-133); `ApproxIndex`; the `index` reason for an approximate index |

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
6. **Platform behaviour still to measure.** Settled by M0: the 32-byte counter write is not seen as one by a mapped reader on any of the three systems, while each 8-byte value is whole (STO-111; `docs/research/benchmarks/m0-platform-measurements.md`, counter write); the lock library's handling of lock files on release and across threads holds on all three (STO-193). Settled in this revision: the reader uses the `seq` protocol of STO-111, which must exclude, not only tolerate, a mixed read, because a read that paired an old `row_count` with a new `high_water` would leave the rows of the last append out of both the scanned rows and the delta (STO-120), a miss STO-117 does not repair. Still open for M1: (a) whether the order of the three publishing writes is seen in order by a mapped reader on each system, which the STO-111 test checks; (b) unlinking a mapped generation on each system (STO-116).
7. **Cache tables.** Settled for spec 04: its query-time LLM cache is `llm_cache` with `llm_cache_inputs`, and propagation deletes entries whose inputs include a lost chunk (spec 01, section 9, step 8). Settled for spec 05: its result cache is `result_cache`, keyed on the index epochs of the corpora searched (QRY-180). Every cache follows the pair-verdict rule (deletable at any time, no dependents) and is among the `empty_tables` choices (STO-300).
8. **Unmeasured figures and builds.** The `dbstat` virtual table (STO-301) depends on the SQLite build and was not checked on the uv-managed interpreter. Vector file rebuild time, `VACUUM INTO` time and space on a multi-gigabyte corpus, total `corpus.db` size at 1M chunks and keyword query time at 1M chunks are estimates. The research measured exact search, multi-process SQLite and the keyword experiment on synthetic or code data only, on a shared machine.
9. **Plugin data directory.** Settled: Claude Code gives it as `${CLAUDE_PLUGIN_DATA}`, which the launcher passes to the server as `RETRELLYSRAG_PLUGIN_DATA` (PLG-033). STO-019 states the caches-only rule and the fallback.
10. **Platform claims tested in M0.** The M0 tests ran on Windows, macOS and Linux (CI) and on the development Mac. (a) Partly settled: the temporary file systems were `apfs`, `ntfs` and `ext4`, all on the known-local list (STO-012), and on the real Mac every folder under `Mobile Documents` was refused by the path rule while `~/Library/CloudStorage/` was empty (`docs/research/benchmarks/m0-platform-measurements.md`, file-system names). Still open: the macOS file-system names for exFAT, macFUSE, FUSE-T and FSKit, what a `~/Library/CloudStorage/` folder reports, real OneDrive, Dropbox and Google Drive folders on Windows (research 04, section 9.1 marks the sync and scanner risk unverified; research 10, part B), and whether the prefix match of STO-013 for `OneDrive`, `Dropbox` and `Google Drive` refuses unrelated folders. The hints keep saying "heuristic". (b) Settled: SQLite and the lock library open a `\\?\` path on Windows (STO-014). (c) Open: whether a virus scanner or indexer causes sharing errors on `os.replace` in `originals/` (STO-140). Found in M0: on Windows the first open of a database after a process was killed can fail briefly with `disk I/O error`, because the killed process's handles outlive it. Settled for M1: the open path after a crash retries that open briefly under STO-140's file retry rule, with a test that kills a writing process on Windows and opens the database at once. It is STO-341 (M1). (d) Settled: the lock behaviours of STO-193 hold on all three systems. (e) Settled: the originals store (STO-140) and vector files (STO-113) use `F_FULLFSYNC` on macOS, the originals store syncs the fan-out directory on POSIX, and every database sets `checkpoint_fullfsync` on macOS (section 4, with its measured cost).
11. **One worker per corpus, not one per machine.** Settled by D-050: per-corpus leases stay (MST-032), and STO-163 limits `cpu-heavy` jobs across the data home with slot lock files.
12. **No holder after a takeover from a stalled process (section 12; revisit in M1).** After a step-5 takeover from a stalled holder and a clean exit of that successor, the registry row has a null `holder_id` while the stalled process still holds `worker.lock`. Every later acquire then returns `held_elsewhere` at step 4, so no process can acquire the corpus until the stalled process dies (the operating system frees the lock) or resumes and notices the loss (its heartbeat finds zero rows and it frees the lock). Jobs wait meanwhile; nothing is lost. Fix adopted for M1: Release also writes `worker_leases.released_at` (UTC); at step 4, a row whose `holder_id` is null and whose `released_at` is older than the lapse time while the lock is still held proceeds as step 5, whose transaction re-checks that the row is still released and still that old. It is sound: a process that has just taken the lock and is in step 3 either writes first (step 5 then sees a holder with a fresh heartbeat and returns `held_elsewhere`) or reads the step-5 holder's fresh row and returns `held_elsewhere`, and the stalled lock owner is fenced by its generation (STO-197). Test: A stalls holding the lock, B takes over and exits cleanly, and C acquires once `released_at` is older than the lapse time. It is STO-342 (M1).
13. **`data.check.sample_pct` has no user.** STO-281 item 1 now examines every placement, and `check_corpus` has only the levels `quick` and `full`, so no check in this file samples. The key stays in section 20 and in spec 12 until then. Either a sampled level gets defined (with spec 13) or the key is removed with spec 12.
14. **File writes by a holder that loses the lease mid-way.** File writes are check-then-act: the fence and the heartbeat rule are checked before them, outside any write transaction (STO-143, STO-197, STO-198), and a holder can stall between the check and the write. (a) Originals purge: a holder that resumes after a successor has committed a new version with the same content (whose `put` kept the existing object, STO-140) deletes a file that the new version references. The fence then refuses the purge's row transaction, so the row stays with no file; `check_corpus` reports it (STO-281, item 6) and nothing repairs it except a new sync of the source. (b) Vector files: a stale holder can append to or tombstone a file the successor now writes (STO-111, STO-115), or build or remove a generation (STO-113, STO-116); STO-117 keeps search correct, and a rebuild repairs the file, which is derived. Candidate fixes, to settle in M1: for (a), move each object into the corpus's `tmp/` before the row transaction and delete it only after the commit, moving it back if the transaction is refused; for (b), the writer records its lease generation in the vector-file header and the successor rebuilds, at step 6, any file whose recorded lease generation is not its own. It is STO-343 (M1).
