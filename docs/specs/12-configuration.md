# 12 - Configuration

| | |
|---|---|
| Status | approved |
| Last changed | 2026-12-05 |
| Implements decisions | D-038, D-040 (CFG-015), D-041 (section 13); keys of D-050; D-054 (CFG-105); D-061 to D-063; D-069, D-070, D-105; D-072 (CFG-057); D-081; D-082; D-092 |
| Observes decisions | D-024, D-025, D-039; MST-131 to MST-134 |
| Requirement prefix | `CFG` |
| Depends on | 00 to 11, 13, 14, 15; interfaces to 16 |

## 1. Purpose

Every switch and threshold in RetrellysRAG is a configuration key. This file compiles
those keys from the specs that introduced them. It changes no key: a key's name,
type, default and meaning belong to its owner spec. What this file owns is how the
layers combine, where each layer lives and how it is written, environment variables,
validation, `config explain`, who may write each key, and the behaviour of the
`config` tool.

## 2. Layers

Master section 10 fixes the order, most specific last.

| # | Layer | Name in output | Store | Written by |
|---|---|---|---|---|
| 1 | Built-in defaults | `default` | The key registry in code (CFG-100) | A release |
| 2 | User config | `user` | `config.toml` in the data home (section 3.1) | `config` tool, CLI, setup, the plugin (section 10) |
| 3 | Corpus config | `corpus` | `corpus_settings` table of that corpus's `corpus.db` (section 3.2) | `corpus_configure`, `config` tool, CLI, the owning tools |
| 4 | Project file | `project` | `.retrellysrag.toml` (spec 07 section 9) | A person editing the file. No tool writes it |
| 5 | Per-call parameters | `call` | Parameters of one tool call or CLI command | The caller, for that call only |

Arguments and environment variables (section 4) are not a layer. They set a closed
list of process settings and rank above the user file for those.

| ID | Requirement |
|---|---|
| CFG-001 | The effective value of a key is the value in the most specific layer that holds one, among the layers the key may be held in (the Layers column of section 5). A layer holds a value for a key only when one is set; there is no stored null. |
| CFG-002 | Each key has a set of allowed layers in the registry, and may have a narrower set of allowed values in one layer (CFG-100). A value found in a layer outside that set is ignored on load (CFG-110) and refused on write (CFG-121). |
| CFG-003 | The corpus layer applies only to an operation that names a corpus. A query reads each searched corpus's own corpus layer for the keys that allow it, and the user layer for the rest, once per query. A key set only at the user layer is therefore one value for all corpora. |
| CFG-004 | The project layer holds only the keys of spec 07 section 9. It is read through spec 07's resolver (COR-090, COR-091) and wins over the user and corpus layers for those keys, except `conflicts.resolution`, which applies only when the corpus layer holds no value for that corpus (D-069). Subscriptions are not merged by this file; spec 07 section 8 owns their resolution. |
| CFG-005 | The per-call layer holds only the parameters of section 2.2. Each is validated like the key it overrides, and the owner's clamp applies (for example `query.max_token_budget`). |
| CFG-006 | A caller that reads configuration gets one immutable snapshot per query or job step. A write that lands during a query takes effect for the next one. Corpus-layer values are read inside the query's read transaction (STO-052), so they agree with the epoch the query records. A corpus-layer change is seen at the next read transaction. |
| CFG-007 | Other server processes see a changed `config.toml` at their next resolution, found by file size and modification time (CFG-353; from M1 COR-115 adds the registry and the project file). Each key takes effect at one of four points (table below); the registry records it per key or key family (CFG-100), and a test changes a key of each family and checks it does not act sooner. A key takes effect at the next call unless the table below says otherwise. |
| CFG-008 | The table below is the registry's `takes_effect` field. A write by a tool says in its result `notes` when the key takes effect at `job` or `restart`, so a person is not told a change is live when it is not. |

| Takes effect | Keys |
|---|---|
| `connection`: the next database connection the process opens | `data.sqlite.*`, `data.querylog.busy_timeout_ms` |
| `job`: the next job or job step that starts, never one already running | `ingest.*`, `data.vectors.*`, `data.keyword.*`, `data.ann.*`, `data.text.*`, `models.embed.*`, `models.work.*`, the `tiers.*` keys a build reads, `escalation.*`, `evaluation.golden.*` |
| `restart`: the next start of the server, worker or command | `hardware.threads`, `.background_threads`, `.search_threads`, `.max_open_vector_files`, `data.worker.*`, `data.permissions.enforce`, `models.cache_dir` |
| `call`: the next call of the tool or command | every other key |

### 2.1 Merging

| ID | Requirement |
|---|---|
| CFG-010 | **Scalars** (bool, integer, number, text, enumeration, date): the more specific layer's value replaces the less specific one. |
| CFG-011 | **Lists** (including lists of tables such as `ingest.sources` and `conflicts.authority_rules`) are replaced whole. Lists from two layers are never concatenated, so an `unset` at the specific layer returns the whole list of the layer below. |
| CFG-012 | **Tables** (such as `tiers.t1.field_weights`, `conflicts.scope_defaults`) merge per leaf key: a leaf set in a more specific layer replaces that leaf only. The same applies to each `<name>` of a key family (`providers.<name>.*`, `models.assign.<role>.*`). |
| CFG-013 | `unset` removes a value from one layer. It never writes the default into that layer, and it returns the key to the layer below. |
| CFG-014 | A **derived default** is computed when no layer holds a value, and the registry says so. The mechanism is M0 and is tested with a test-only key; each rule below is tested in the milestone in which its key enters the registry (section 13), because it needs that subsystem's presets or detection: `tiers.switches."<switch>"` from the preset of the corpus's `tiers.tier`; `conflicts.detection` (`free` at T0 and T1, `local` from T2, master 6.2); `hardware.search_threads` and `hardware.threads` (automatic, from the hardware); `ingest.chunk.tokenizer` (the embedder's at creation, fixed); `models.assign.<role>` (spec 09 section 2, by hardware profile). |
| CFG-015 | The config layer offers `settings_fingerprint(context)`: the first 16 hex of SHA-256 over the canonical JSON of the effective values of every key marked `Aq = y` in section 5, taken from the default, user and project layers. Corpus-layer values are covered by each corpus's index epoch (STO-151). Spec 05 includes the fingerprint in its result-cache key beside the epochs and the subscription fingerprint (COR-114), so a change to a user-level query setting cannot return a cached package (D-040). A key whose effect on results is in doubt is marked `y`: a wrong `y` costs one cache miss, a wrong `n` can return a stale package. |

### 2.2 Per-call parameters

Spec 10 owns the parameters. This table says which key each overrides.

| Parameter (tool) | Key it overrides | Layers it can override |
|---|---|---|
| `depth` (`search`) | `query.depth` | user, project |
| `resolution`, `detection` (`search`) | `conflicts.resolution`, `conflicts.detection` | user, corpus, project |
| `token_budget`, `result_size` (`search`, `expand`) | `query.token_budget`, `query.result_size` | user |
| `budget_usd` (`search`) | `query.budget.auto_usd` at depth `auto` and `query.budget.deep_usd` at depth `deep` (no effect at `fast`), clamped to `budgets.query.max_usd` (QRY-040, OPS-061) | user |
| `max_chars` (`open_source`) | `query.open_source.max_chars` | user |
| `max_items` (`work_next`) | `models.work.batch_items` | user |

| ID | Requirement |
|---|---|
| CFG-020 | A per-call parameter never changes a stored layer. `deep`, `answer` mode and every parameter that starts a paid step are consent matters of specs 05 and 13, not configuration. |
| CFG-021 | No other key has a per-call form. In particular no tool parameter sets a security key, a standing budget or cap (`budgets.*`), an access rule or an approval list. The one money parameter is `budget_usd` of `search`: it sets the allowance of one query's paid steps, it is clamped to the ceiling `budgets.query.max_usd` and so can never raise it, and it changes no stored layer (CFG-020). |

## 3. Files and formats

### 3.1 `config.toml`

The user layer is the file `config.toml` in the data home (STO-010, STO-011). It is
UTF-8 TOML 1.0. Each root of master section 10 is a top-level table. The file has no
version key; a key the running version does not know is kept (CFG-111).

```toml
[data]
allow_unsafe_paths = false
[data.approvals]
preapproved_tools = []              # CLI or hand edit only (CFG-203)

[models.assign.embed]
provider = "local"
model = "static-default"            # catalog key, spec 09

[providers.claude]
kind = "anthropic"
credential_ref = "env:ANTHROPIC_API_KEY"   # a reference, never a key (MOD-040)

[tiers.t2]
rerank_n = { cpu = 20 }

[[subscriptions.default]]
corpus = "project-specs"
retrieval_weight = 1.0
trust_tier = "normal"

[budgets.corpora.project-specs]
cap_usd = 5.0
```

| ID | Requirement |
|---|---|
| CFG-030 | The file is read with the standard-library TOML parser and never executed. It is created on the first write; from M1 it has the owner-only mode of SEC-222 when `data.permissions.enforce` is true. A missing file is an empty user layer. |
| CFG-031 | Writes follow section 3.5. The server never rewrites the file except to apply a write of section 9 or 10. |
| CFG-032 | No code path of this file writes a credential value to `config.toml`: a `credential_ref` holds a reference (MOD-040, SEC-210). From M1, CFG-123 adds the secret-rule scan of every other value. |

### 3.2 The corpus layer

| ID | Requirement |
|---|---|
| CFG-035 | The corpus layer is the `corpus_settings` table (`key`, `value_json`, `updated_at`) of `corpus.db`, confirmed by spec 07 section 5 and STO section 5. `key` is the canonical key string of CFG-040; `value_json` is the JSON form of the value (CFG-042). No row means no value in the layer. |
| CFG-036 | The table travels with export, snapshot and restore. It never holds `privacy.cloud_permission` (registry, machine-local, COR-064), budgets, access rules, provider or credential data. |
| CFG-037 | Two kinds of fact about a corpus live in `corpus_meta` and are never rows of `corpus_settings`. **Fixed facts**: `corpus_uid` and `sizing_tokenizer`, shown as the key `ingest.chunk.tokenizer` (COR-003); a write returns `COR_KEY_FIXED`. **The embedder assignment** `embed_assignment` (spec 02), shown as the corpus layer of the keys `models.assign.embed.provider` and `.model`; it is not fixed: only `model_assign` (MOD-152) changes it and, before M3, the CLI (spec 09 section 17); a `config` tool write returns `CFG_KEY_NOT_WRITABLE`, owner `model_assign`. `config get` and `explain` show both kinds as read-only entries of layer `corpus`. There is no configuration key named `models.embed`; `models.embed.*` holds only the tuning keys of section 5.2. |
| CFG-038 | A write to `corpus_settings` is a short single transaction that any server process may make (COR-062, STO-053). When the key is marked `Aq = y` the same transaction raises the index epoch with reason `settings:<key>` (COR-061, STO-151). |

### 3.3 The project file

Spec 07 section 9 owns the file, its location, its size limit and its whitelist
(`version`, `inherit`, `exclude`, `[[subscribe]]`, `[query] depth`, `[conflicts]
resolution`, `[setup.<corpus_id>]`). This file adds only the mapping to keys.

| ID | Requirement |
|---|---|
| CFG-039 | `[query] depth` is the key `query.depth` and `[conflicts] resolution` is the key `conflicts.resolution`, in layer `project`. No other configuration key can be held there. The registry carries a narrower set of values for layer `project`: `query.depth` allows `fast` and `auto` and refuses `deep`; `conflicts.resolution` allows all three values (spec 07 section 9). A refused value is an invalid value of layer `project` (CFG-110, CFG-114). |

### 3.4 Key syntax

| ID | Requirement |
|---|---|
| CFG-040 | A key is written as dot-separated segments. A segment that contains a dot, or a character outside `A-Za-z0-9_-`, is double-quoted with TOML basic-string escapes. The key parser is the TOML key parser. The canonical form (used in `corpus_settings`, `config` results, audit events and logs) quotes a segment only when it must. |
| CFG-041 | **Switch keys.** The final form for every spec is `tiers.switches."<switch>"`, with the switch named as in master section 6.2, for example `tiers.switches."index.dense"`, `tiers.switches."query.multi_phrasing"`. In a TOML file this is `[tiers.switches]` followed by `"index.dense" = true`, or the dotted form. The one switch of 6.2 not held there is `conflicts.detection`, which is the `conflicts` key of that name (spec 08 section 14, spec 07 section 5). Spec 04 section 14 and spec 07 section 5 use the first form already. |
| CFG-042 | Value types map between TOML and JSON as follows: bool, integer, float (a `number` key accepts an integer), string, array, table. A `date` key is a TOML local date or the JSON string `YYYY-MM-DD`. A switch with values on and off is a boolean; a switch with `off`, `lazy`, `eager` is a string; `retrieve.fusion` is the string `rrf` or `convex`. A JSON number with an integral value such as `5.0` is accepted for an integer key. JSON `null` is never a value: `unset` removes. |
| CFG-043 | A key is case-sensitive. A placeholder segment in a key pattern (`<role>`, `<type>`, `<switch>`, `<corpus_id>`, `<name>`, `<format_id>`) must match what its owner defines: a role of master section 7, a conflict type of master 8.4, a switch of 6.2, an existing `corpus_id` the context can see, a bare TOML key for a provider name, a format id of spec 03. The `<corpus_id>` and `<format_id>` checks apply from M1, when corpora and parsers exist. |

### 3.5 Writing `config.toml`

| ID | Requirement |
|---|---|
| CFG-045 | A write takes an exclusive lock on `config.toml.lock` in the data home (waiting up to 5 s `[CAL]`), re-reads the file, applies the one change, writes a temporary file in the same directory, flushes it, and replaces `config.toml` by an atomic rename. A failure at any step leaves the old file in place. |
| CFG-046 | A write preserves comments, key order, unknown keys and the formatting of every part it does not touch. A permissive-licence TOML writer does this. The candidate is `tomlkit` (MIT, pure Python, supports Python 3.12 and 3.13; checked on its package index entry on 2026-11-16); the M0 plan confirms it under MST-022. |
| CFG-047 | A write that would leave the file unparseable is refused and nothing is written. |

## 4. Environment variables and server arguments

The agent's MCP server configuration is where a host sets these. A project file cannot.

| Setting | Argument | Variable | Falls back to | Owner |
|---|---|---|---|---|
| Data home | `--data-home` | `RETRELLYSRAG_HOME` | `data.home` in the `config.toml` at the default location, then the platform default | STO-011 |
| Toolsets | `--toolsets` | `RETRELLYSRAG_TOOLSETS` | `query` | API-111 |
| Offline switch | `--offline` | `RETRELLYSRAG_OFFLINE` | `privacy.network.offline` | SEC-146 |
| Project directory | `--project-dir` | `RETRELLYSRAG_PROJECT_DIR` (and the host's `CLAUDE_PROJECT_DIR`) | roots, working directory | COR section 7 |
| Profile | `--profile` | `RETRELLYSRAG_PROFILE` | `subscriptions.profile` | COR section 7 |
| Default provider | none | `RETRELLYSRAG_DEFAULT_PROVIDER` | `models.default_provider` | MOD-002, PLG-053 |
| Plugin cache directory | none | `RETRELLYSRAG_PLUGIN_DATA` | `<data home>/cache/` | STO-019, PLG-033 |
| CLI output format | `--output`, `--json` | `RETRELLYSRAG_FORMAT` | `human` | PLG-310 |

| ID | Requirement |
|---|---|
| CFG-050 | The set of variables above is closed. There is no general `RETRELLYSRAG_<KEY>` override of an arbitrary key, so nothing that can set a process variable can change an approval, a budget or a security key (open point 6). The only other variables the server reads are credentials, not configuration: (1) those a `credential_ref` of the form `env:<VARIABLE>` names; (2) `RETRELLYSRAG_ANTHROPIC_KEY`, the key collected by the plugin's setup prompt (MOD-041, PLG-052); (3) the credential variables the provider SDKs read themselves (MOD-041, MOD-046): `ANTHROPIC_API_KEY`, `ANTHROPIC_AUTH_TOKEN` and those MOD-046 lists. The SDKs' base-URL and custom-header variables have no effect, because the adapters pass the endpoint and headers explicitly (D-063). None of the three sets a key of section 5. `RETRELLYSRAG_EXTRAS` is read by the plugin launcher only, never by the server (PLG-163). The `hook` command and the launcher also read the host variables `CLAUDE_PLUGIN_OPTION_DATA_HOME`, `CLAUDE_PLUGIN_OPTION_PROFILE`, `CLAUDE_PROJECT_DIR` and `CLAUDE_PLUGIN_DATA` (PLG-033, PLG-141), and never `CLAUDE_PLUGIN_OPTION_API_KEY`. |
| CFG-051 | Precedence for each setting: argument, then variable, then the file key, then the default. Two settings have a longer chain, which their owner states: the project directory is the argument, `RETRELLYSRAG_PROJECT_DIR`, `CLAUDE_PROJECT_DIR`, the host's roots, then the working directory (spec 07 section 7); the profile is the argument, `RETRELLYSRAG_PROFILE`, `subscriptions.profile`, then none. Arguments and variables are fixed for the process, so `tools/list` does not change (API-111). An empty environment variable is treated as unset, for every variable of this section (PLG-031); CFG-052 applies the same to `RETRELLYSRAG_OFFLINE`. |
| CFG-052 | Offline is the exception to ordered precedence: it is on when any of the argument, the variable or the file key is true (SEC-146). `RETRELLYSRAG_OFFLINE` set to `1`, `true` or `yes` (any case) is true; unset, empty, `0`, `false` or `no` has no effect; any other value is treated as true and raises notice `CFG_ENV_INVALID`. A variable can therefore tighten the policy and never loosen it. |
| CFG-053 | `data.home` is read only from the `config.toml` at the default location (STO-011). A `data.home` found in a `config.toml` inside a redirected data home is ignored with notice `CFG_KEY_IGNORED`, reason `wrong_layer`, so redirects never chain. A relative `data.home` is ignored with reason `invalid_value` (STO-344, M1). |
| CFG-054 | `config explain` names the argument or variable that supplies a setting and whether it is set. It never prints the resolved absolute path of the data home or of any configuration file. |
| CFG-055 | The CLI accepts the same arguments and honours the same `RETRELLYSRAG_*` variables, apart from `--toolsets` and `RETRELLYSRAG_TOOLSETS`, which only the server reads, and `RETRELLYSRAG_FORMAT`, which only the CLI reads. It never reads a `CLAUDE_PLUGIN_OPTION_*` variable: the host does not give them to commands run through the Bash tool (research 06, section 5). Spec 11 gives the syntax. |
| CFG-056 | The session-start hook reads host variables only (PLG-141). It finds the data home in this order: `CLAUDE_PLUGIN_OPTION_DATA_HOME` (empty counts as unset, CFG-051), the `data.home` redirect in the `config.toml` at the default location (STO-011), the platform default (STO-010); a relative `CLAUDE_PLUGIN_OPTION_DATA_HOME` or redirect is ignored with its notice and the next source applies (STO-344, M1). It takes the profile from `CLAUDE_PLUGIN_OPTION_PROFILE` and the project from `CLAUDE_PROJECT_DIR`, and reads no `RETRELLYSRAG_*` variable. |
| CFG-057 | **Invalid process settings.** `--toolsets` or `RETRELLYSRAG_TOOLSETS` naming a toolset other than `query`, `admin` or `work`: exit 2 with `PLG_USAGE`, before the server serves (API-111). `RETRELLYSRAG_FORMAT` outside the formats of PLG-310, or (from M4, PLG-056) `RETRELLYSRAG_DEFAULT_PROVIDER` outside the values of `models.default_provider`: the variable is ignored, notice `CFG_ENV_INVALID` is raised, and the next source in the chain supplies the value. `RETRELLYSRAG_PROFILE` is passed as text; a profile that does not exist is COR-105's case (notice `COR_PROFILE_NOT_FOUND`), not a configuration error. A notice names the variable and never its value. |

## 5. The key inventory

Every key of every owner spec, grouped as the owners group them. The owner's meaning
is not repeated. A default shown without a mark is `[CAL]`; a mark `[LIT]` is the owner's, and the owner's source stands next to it in the row.

**Layers** (besides `default`, which every key has): `U` user, `C` corpus, `P` project, `Q` per call (section 2.2). **Class** (section 8): `A` user key; `B` user and corpus key written by `corpus_configure`; `S` security key; `T` owning tool; `F` fixed at creation; `L` CLI or file only; `P` plugin-written; `V` held in the registry, read-only to `config`. **Restrictive keys** are those of the table in section 6.1 (CFG-116); every `S` key is one. When a key takes effect is the table of CFG-007. **Aq**: `y` when a change alters what a search returns (spec 07 section 5 for corpus keys; this file's classification for the others, open point 7).

### 5.1 `data` (spec 02 section 20, spec 13, spec 10, spec 11, spec 15)

| Key | Type | Default | Layers | Class | Aq |
|---|---|---|---|---|---|
| `data.home` | text | platform default (STO-010) | U (default-location file only, CFG-053) | L | n |
| `data.allow_unsafe_paths` | bool | false | U | A | n |
| `data.sqlite.synchronous` | enum `NORMAL`, `FULL` | `NORMAL` | U | A | n |
| `data.sqlite.busy_timeout_ms`, `.read_txn_max_s`, `.wal_truncate_bytes` | int, number, int | 30000 `[LIT]` (research 04, 9.1), 2, 268435456 | U | A | n |
| `data.text.compression_level` | int | 6 | U | A | n |
| `data.keyword.split_identifiers`, `.trigram` | bool | true, false | U | A | n |
| `data.keyword.rebuild_batch_ids` | int | 10000 | U | A | n |
| `data.tmp.max_age_hours` | int | 24 | U | A | n |
| `data.vectors.db_dtype` | enum `float16`, `float32` | `float16` | U | A | n |
| `data.vectors.headroom_pct`, `.compact_tombstone_pct`, `.search_block_rows`, `.delta_max_rows`, `.rebuild_batch_rows`, `.reuse_grace_hours`, `.sqlite_scan_rows` | int | 10, 20, 65536, 50000, 50000, 24, 20000 | U | A | n |
| `data.ann.offer_bytes`, `.offer_p95_ms`, `.min_recall`, `.recall_samples` | int, int, number, int | 6442450944, 300, 0.95, 200 | U | A | n |
| `data.worker.heartbeat_s`, `.lapse_s`, `.election_poll_s`, `.max_running_jobs`, `.max_cpu_heavy_jobs`, `.max_crash_resumes`, `.max_busy_s` | int | 10, 60, 30, 1, 1, 3, 3600 | U | A | n |
| `data.jobs.retention_days`, `.status_window_h` | int | 30, 24 | U | A | n |
| `data.migrations.keep_backups`, `data.check.sample_pct`, `data.querylog.busy_timeout_ms` | int | 2, 5, 250 | U | A | n |
| `data.approvals.ttl_hours`, `.elicit_timeout_s` | int | 72, 90 | U | A | n |
| `data.approvals.preapproved_tools` | list of text | empty | U (CFG-203) | L | n |
| `data.audit.retention_days` | int | 730 (0 keeps all) | U | A | n |
| `data.snapshots.auto_keep`, `.auto_retention_days`, `.warn_bytes`, `.bulk_removal_pct`, `.reprocess_min_docs` | int | 3, 30, 10737418240, 25, 100 | U | A | n |
| `data.snapshots.auto` | list | all reasons of OPS section 10 | U | A | n |
| `data.export.verify` | bool | true | U | A | n |
| `data.disk.corpus_warn_bytes`, `.min_free_bytes`, `.cache_s` | int | 21474836480, 5368709120, 300 | U | A | n |
| `data.neardup.max_clusters`, `data.status.check_ttl_s` | int | 500, 300 | U | A | n |
| `data.status.hook_enabled` (spec 11) | bool | true | U | A | n |
| `data.status.hook_max_chars`, `.hook_time_limit_ms` (spec 11) | int | 1500, 3000 | U | A | n |
| `data.cli.follow_interval_s`, `.worker_idle_exit_s` (spec 11) | int | 2, 300 | U | A | n |
| `data.permissions.enforce` (spec 15) | bool | true | U | S | n |

SQLite settings with no key are not configurable: `journal_mode` (`WAL`), `foreign_keys`, `auto_vacuum`, `application_id`, `query_only`, `secure_delete` and the page and cache sizes of spec 02 section 4. Only `synchronous` and `busy_timeout` have keys.

### 5.2 `hardware`, `providers`, `models` (spec 02, spec 09, spec 15)

| Key | Type | Default | Layers | Class | Aq |
|---|---|---|---|---|---|
| `hardware.profile` | enum `auto`, `cpu`, `gpu-small`, `gpu-large`, `apple` | `auto` | U | A | y |
| `hardware.detected`, `hardware.timings` | table | written by plugin | U | P | n |
| `hardware.threads`, `.background_threads`, `.timing_max_age_days` | int | 0, 0, 90 | U | A | n |
| `hardware.search_threads`, `.max_open_vector_files` (spec 02) | int | 0 (derived), 16 | U | A | n |
| `providers.<name>.kind` | enum `anthropic`, `openai_compatible`, `local`, `host_delegated`, `none` | unset (no value until a person sets one; `none` is a value) | U | A | n |
| `providers.<name>.base_url`, `.credential_ref` | text | none | U | A | n |
| `providers.<name>.max_concurrency` | int | per MOD-190 | U | A | n |
| `models.assign.<role>.provider`, `.model` | text | spec 09 section 2 | U C (for `embed`, the corpus layer is `embed_assignment` of `corpus_meta`, CFG-037) | T (`model_assign`; before M3 the CLI) | y for `embed`, `rerank`, `nli`, `classify`, `ner`; n for LLM roles (MOD-151) |
| `models.default_provider` | enum `auto`, `anthropic`, `openai_compatible`, `host_delegated`, `none` | `auto` | U | A | n |
| `models.provenance` | enum `disclose`, `strict` | `disclose` | U | A | y |
| `models.licence_overrides`, `.custom_code_allowlist` | list | empty | U | A | n |
| `models.cache_dir` | text | `<data home>/models/weights` | U | A | n |
| `models.verify_on_load` (spec 15) | enum `size`, `hash` | `size` | U | S | n |
| `models.embed.time_budget_minutes`, `.backfill_budget_hours`, `.truncation_warn_pct` | int | 30, 8, 5 | U | A | n |
| `models.embed.backfill` | enum `off`, `ask`, `upgrade` | `ask` | U | A | n |
| `models.catalog.community_enabled`, `.check_days` | bool, int | false, 30 | U | A | n |
| `models.scout.max_drafts`, `models.price_stale_days` | int | 20, 90 | U | A | n |
| `models.bakeoff.max_candidates`, `.overrun_factor`, `.speed_margin_pct` | int, number, int | 4, 1.2, 30 | U | A | n |
| `models.calls.max_retries`, `.timeout_read_s`, `.batch_requests`, `.batch_poll_s` | int | 5, 120, 10000, 60 | U | A | n |
| `models.work.batch_items`, `.max_batch_items`, `.lease_s`, `.max_lease_expiries`, `.max_attempts`, `.volume_warn_items` | int | 20, 50, 900, 3, 2, 500 | U | A | n |
| `models.work.prefix_max_overlap_pct`, `.assumed_items_per_min` | int | 50, 10 | U | A | n |
| `models.fit.ram_share_pct` | int | 60 | U | A | n |
| `models.embed.batch_local`, `.batch_torch`, `.batch_api` | int | 32, 16, 64 | U | A | n |
| `models.embed.write_overhead`, `.multilingual_share_pct`, `.est_chars_per_token`, `.est_chunk_tokens` | number, int, int, int | 1.1, 10, 4, 350 | U | A | n |
| `models.timing.repeats`, `.noisy_pct`, `.max_measure_s` | int | 3, 30, 60 | U | A | n |
| `models.timing.embed_passages`, `.nli_pairs`, `.ner_words` | int | 64 `[LIT]` (research 03, 10.2), 8, 5000 | U | A | n |
| `models.calls.timeout_connect_s`, `.timeout_embed_s`, `.timeout_local_llm_s`, `.backoff_base_s`, `.backoff_cap_s`, `.record_chars` | int | 10, 60, 600, 1, 60, 2000 | U | A | n |
| `models.calls.batch_queue_requests` | int | 200000 `[LIT]` (research 03, 7.1) | U | A | n |
| `models.estimate.low_pct`, `.stale_widen_pct` | int | 20, 25 | U | A | n |
| `models.estimate.default_tokens_in`, `.default_tokens_out` | int | 800 `[LIT]`, 100 `[LIT]` (research 03, 7.1) | U | A | n |

### 5.3 `ingest` (specs 01, 03, 15)

| Key | Type | Default | Layers | Class | Aq |
|---|---|---|---|---|---|
| `ingest.sources` | list of tables | empty | C | B (also `ingest`) | n |
| `ingest.originals.store` | bool | true | U C | B | n |
| `ingest.history.searchable` | bool | false | U C | B | y |
| `ingest.history.retention_versions`, `.retention_days` | int | 3, 365 (0 no limit) | U C | B | n |
| `ingest.originals.warn_bytes` | int | 10 GiB | U | A | n |
| `ingest.origin.read_os_metadata`, `.redact_query` | bool | true, false | U | A | n |
| `ingest.locator.affix_chars` | int | 32 | U | A | n |
| `ingest.ignore.default_excludes` | list | ING-017 | U C | B | n |
| `ingest.unknown_text_as_plaintext`, `ingest.language.detect` | bool | true, true | U C | B | n |
| `ingest.limits.max_file_bytes`, `.parse_timeout_s` | int | 104857600, 300 | U C | B | n |
| `ingest.parse_workers`, `ingest.retries` | int | 0 (auto), 2 | U C | B | n |
| `ingest.sync.on_removed`, `.max_removed_fraction` | enum `remove`, `report`; number | `remove`, 0.5 | U C | B | n |
| `ingest.sync.min_removed_for_guard` | int | 20 | U C | B | n |
| `ingest.url.max_bytes`, `.max_redirects`, `.min_refetch_minutes` | int | 52428800, 5, 60 | U C | B | n |
| `ingest.url.allow_private` | bool | false | U (user configuration only, spec 15 section 20) | S | n |
| `ingest.url.user_agent` | text | `RetrellysRAG/<version>` | U C | B | n |
| `ingest.git.max_history_commits` | int | 20000 | U C | B | n |
| `ingest.special.tables`, `.figures_extract`, `.figures_describe` | bool | true, false, false | U C | B | n |
| `ingest.special.ocr`, `.formulas` | enum `auto`, `off`, `force`; enum `auto`, `on`, `off` | `auto`, `auto` | U C | B | n |
| `ingest.layout.enabled`, `.formats`, `.max_pages_per_file` | bool, list, int | false, `["pdf"]`, 300 | U C | B | n |
| `ingest.parsers.<format_id>` | text | unset | U C | B | n |
| `ingest.ocr.engine`, `.min_chars_per_page`, `.min_confidence` | enum `rapidocr`, `tesseract`; int; number | `rapidocr`, 20, 0.5 | U C | B | n |
| `ingest.tables.wide_columns`, `.summary_rows` | int | 12, 3 | U C | B | n |
| `ingest.pdf.strip_running_headers`, `.heading_size_ratio` | bool, number | true, 1.15 | U C | B | n |
| `ingest.notebook.include_outputs` | bool | false | U C | B | n |
| `ingest.dates.body_scan_chars`, `.body_max_candidates` | int | 20000, 10 | U C | B | n |
| `ingest.scope.path_rules`, `.metadata_keys`, `ingest.tags.path_rules` | list | empty | U C | B | n |
| `ingest.scope.use_git_tag` | bool | true | U C | B | n |
| `ingest.chunk.tokenizer` | text | embedder's at creation | C (fixed) | F | n |
| `ingest.chunk.target_tokens`, `.overlap_tokens` | int | 350, 0 | U C | B | n |
| `ingest.chunk.max_tokens`, `.min_tokens` | int | 512, 60 | U C | B | n |
| `ingest.chunk.sentence_splitter` | enum `builtin`, `pysbd` | `builtin` | U C | B | n |
| `ingest.code.max_error_fraction` | number | 0.3 | U C | B | n |
| `ingest.refresh.startup_check_budget_ms`, `ingest.watch.debounce_ms`, `.reconcile_minutes`, `.poll_seconds`, `ingest.schedule.interval_minutes` | int | 1500, 2000, 60, 30, 0 | U C | B | n |
| `ingest.watch.enabled` | bool | false | U C | B | n |
| `ingest.secrets.mode` | enum `off`, `report`, `mask`, `skip` | `mask` | U C | S | n |
| `ingest.secrets.allowlist` | list of tables | empty | U C | S | n |
| `ingest.secrets.rules.disabled`, `.rules.extra` | list | empty | U C | S | n |
| `ingest.secrets.entropy.min_length`, `.base64_min`, `.hex_min` | int, number, number | 20, 4.0, 3.0 | U C | S | n |
| `ingest.secrets.max_line_chars` | int | 100000 | U C | S | n |
| `ingest.injection.mode` | enum `flag`, `off` | `flag` | U C | S | n |
| `ingest.injection.allow_paths` | list | empty | U C | S | n |
| `ingest.limits.max_archive_bytes`, `.max_archive_ratio` | int | 1 GiB, 100 | U C | S | n |

### 5.4 `tiers` (spec 04 section 14, spec 06)

The tuning keys below the first three rows are user-level defaults that `corpus_configure` may also set for one corpus (spec 07 section 5; `[CAL]` values are calibrated per corpus, MST-026).

| Key | Type | Default | Layers | Class | Aq |
|---|---|---|---|---|---|
| `tiers.tier` | enum `T0` to `T5` | `T1` | C | T (`tier_set`) | y |
| `tiers.switches."<switch>"` | per switch (CFG-042) | derived from the preset (CFG-014) | C | T (`tier_set`) | y |
| `tiers.pin` | text | none | C | T (`tier_pin`, and `tier_set` with `repin`, ESC-180) | n |
| `tiers.t0.max_corpus_tokens`, `.whole_document_max_tokens` | int | 200000 `[LIT]` (research 01, 1 item 7), 4000 | U C | B | y |
| `tiers.t1.field_weights` | table | heading 2.0, header 1.0, prefix 1.0, body 1.0, ident 0.5 | U C | B | y |
| `tiers.t1.max_query_terms`, `.lexical_k`, `.dense_k`, `.fused_k` | int | 32, 50, 50, 50 | U C | B | y |
| `tiers.t1.rrf_k`, `.rrf_weights` | int, table | 60, 1.0 each | U C | B | y |
| `tiers.t1.convex_alpha` | number | written by calibration | C | P (`fusion_calibrate`) | y |
| `tiers.t1.convex_min_labels`, `.embed_write_batch` | int | 20, 256 | U C | B | y, n |
| `tiers.t1.embed_priority` | enum `background`, `normal` | `background` | U C | B | n |
| `tiers.t1.merge_min_siblings`, `.section_max_tokens`, `.neighbour_window` | int | 2, 1500, 1 | U C | B | y |
| `tiers.t2.rerank_n` | table by profile | cpu 20 `[LIT]` (research 03, 5.3); gpu-small 50, gpu-large 100, apple 50 | U C | B | y |
| `tiers.t2.rerank_time_budget_ms`, `.max_phrasings`, `.llm_phrasings` | int | 2000, 4, 3 | U C | B | y |
| `tiers.t2.original_weight` | number | 2.0 | U C | B | y |
| `tiers.t3.doc_context_max_tokens` | int | 8000 | U C | B | y |
| `tiers.t3.prefix_max_tokens` | int | 100 `[LIT]` (research 01, 2.4) | U C | B | y |
| `tiers.t3.hop_budget`, `.hop_bridge_terms`, `.hop_decay` | int, int, number | 2, 5, 0.5 | U C | B | y |
| `tiers.lazy.check_minutes`, `.promote_min_queries`, `.window_days`, `.max_chunks_per_day` | int | 60, 3, 30, 2000 | U C | B | n |
| `tiers.t4.entity_types` | list | spec 04 section 8.1 | U C | B | y |
| `tiers.t4.ident_min_len`, `.ident_max_df_share`, `.alias_jw`, `.hub_max_df_share` | int, number, number, number | 3, 0.01, 0.95, 0.05 | U C | B | y |
| `tiers.t4.build_batch`, `.walk_k`, `.passage_seed_k` | int | 512, 30, 5 | U C | B | y |
| `tiers.t4.passage_seed_weight` | number | 0.05 | U C | B | y |
| `tiers.t4.ppr_damping`, `.ppr_tol`, `.ppr_max_iter` | number, number, int | 0.85, 1e-6, 50 | U C | B | y |
| `tiers.t4.resolution_factor`, `.recompute_change_share` | number | 1.0, 0.1 | U C | B | y |
| `tiers.t4.split_min_members`, `.max_levels`, `.community_time_budget_s` | int | 200, 3, 900 | U C | B | y |
| `tiers.t4.relevance_gate` | enum `llm`, `rerank` | `llm` | U C | B | y |
| `tiers.t4.pass_chunks`, `.pass_chunks_per_community`, `.pass_zero_streak`, `.pass_test_budget`, `.map_max_chunks` | int | 100, 3, 3, 50, 30 | U C | B | y |
| `tiers.t4.diagnostics.min_entities_per_chunk`, `.max_empty_chunk_share`, `.min_largest_component_share`, `.hub_entity_share`, `.hub_mention_share`, `.max_level0_share`, `.max_singleton_share` | number | 0.5, 0.5, 0.2, 0.01, 0.5, 0.5, 0.8 | U C | B | n |
| `tiers.t1.alpha_step`, `tiers.t4.rerank_gate_prob`, `tiers.t5.follow_up_weight` | number | 0.05, 0.5, 0.5 | U C | B | y |
| `tiers.t4.seed_ngram_max`, `tiers.t4.map_batch_tokens`, `tiers.t5.map_batch_tokens`, `tiers.t5.predicate_max_words` | int | 4, 8000, 8000, 5 | U C | B | y |
| `tiers.t5.entity_types` | list | spec 04 section 9.1 | U C | B | y |
| `tiers.t5.max_entities`, `.max_relations`, `.gleaning_rounds` | int | 20, 30, 0 | U C | B | y |
| `tiers.t5.merge.block_token_df_share`, `.block_min_cosine`, `.accept_jw`, `.reject_jw`, `.reject_cosine` | number | 0.01, 0.85, 0.97, 0.6, 0.7 | U C | B | y |
| `tiers.t5.merge.block_nearest_k`, `.block_max_pairs`, `.adjudicate_batch` | int | 5, 50, 10 | U C | B | y |
| `tiers.t5.relation_weight` | number | 1.0 | U C | B | y |
| `tiers.t5.report_input_max_tokens`, `.report_orphan_grace_days` | int | 8000, 7 | U C | B | y, n |
| `tiers.t5.select_min_rating`, `.global_max_reports`, `.reduce_max_tokens`, `.follow_ups_max` | int | 5, 30, 8000, 3 | U C | B | y |
| `tiers.cache.ttl_days` | int | 30 | U C | B | n |

### 5.5 `query` (specs 01, 05, 10)

| Key | Type | Default | Layers | Class | Aq |
|---|---|---|---|---|---|
| `query.depth` | enum `fast`, `auto`, `deep` (the project file allows `fast`, `auto`) | `auto` | U P Q | A | y |
| `query.max_query_chars`, `.max_ms`, `.parallel_corpora` | int | 2000, 60000, 4 | U | A | y, y, n |
| `query.normalize.stopwords_extra` | list | empty | U | A | y |
| `query.shape.llm_below` | number | 0.5 | U | A | y |
| `query.shape.rules` | table | spec 05 section 4.3 | U | A | y |
| `query.budget.auto_usd`, `.deep_usd` | number | 0, 0.05 | U | A | y |
| `query.budget.paid_max_ms` | int | 30000 | U | A | y |
| `query.fusion.weight_min`, `.weight_max` | number | 0.5, 2.0 | U | A | y |
| `query.fusion.min_per_corpus` | int | 3 | U | A | y |
| `query.relevance.min_rerank_prob`, `.bm25_ratio`, `.dense_ratio` | number | 0.05, 0.3, 0.8 | U | A | y |
| `query.relevance.walk_top` | int | 10 | U | A | y |
| `query.signals.cold_start_queries` | int | 100 | U | A | y |
| `query.signals.cold_top_rerank`, `.fire_percentile` | number | 0.10, 0.10 | U | A | y |
| `query.signals.history_size` | int | 1000 | U | A | y |
| `query.confidence.min_items`, `.min_coverage` | int, number | 2, 0.5 | U | A | y |
| `query.deeper.base_weight`, `.step_weight` | number | 1.0, 1.0 | U | A | y |
| `query.deeper.expand_items`, `.per_source_max`, `.max_listed` | int | 2, 2, 5 | U | A | y |
| `query.links.seed_passages`, `.seed_weight` | int, number | 5, 0.5 | U | A | y |
| `query.result_size`, `.token_budget`, `.max_token_budget` | int | 8, 4000, 9000 | U Q (not `.max_token_budget`) | A | y |
| `query.package.slack`, `.min_item_tokens` | int | 4, 80 | U | A | y |
| `query.answer.max_usd` | number | 0.10 | U | A | y |
| `query.answer.max_items`, `.max_input_tokens`, `.check_ms` | int | 12, 12000, 2000 | U | A | y |
| `query.answer.check` | enum `citations`, `nli` | `citations` | U | A | y |
| `query.answer.unsupported` | enum `drop`, `flag` | `drop` | U | A | y |
| `query.answer.nli_min_entailment` | number | 0.5 | U | A | y |
| `query.answer.context_margin_tokens`, `query.package.chars_per_token` | int | 8000, 4 | U | A | y |
| `query.related.k`, `.terms`, `.per_source_max` | int | 5, 8, 2 | U | A | y |
| `query.shape.llm_max_confidence` | number | 0.9 | U | A | y |
| `query.cache.enabled`, `.semantic` | bool | true, false | U | A | n |
| `query.cache.memory_entries`, `.ttl_hours`, `.max_rows` | int | 256, 24, 2000 | U | A | n |
| `query.cache.semantic_min_cosine`, `.semantic_min_overlap` | number | 0.95, 0.8 | U | A | n |
| `query.session.recent_queries`, `.packages_kept`, `.vector_ttl_s` | int | 20, 20, 600 | U | A | n |
| `query.stale_derived` | enum `exclude`, `flag` | `exclude` | U | A | y |
| `query.grounding_display_max` | int | 5 | U | A | n |
| `query.verification.always_hash` | bool | false | U | A | y |
| `query.verification.max_hash_bytes`, `.timeout_ms` | int | 268435456, 2000 | U | A | y |
| `query.verification.reanchor_min_similarity` | number | 0.85 | U | A | y |
| `query.tool_result_max_tokens`, `.tool_result_max_chars` | int | 9000, 40000 | U | A | n |
| `query.open_source.max_chars` | int | 16000 | U Q | A | n |
| `query.resources.page_size` | int | 100 | U | A | n |

### 5.6 `escalation`, `conflicts` (specs 06, 08)

| Key | Type | Default | Layers | Class | Aq |
|---|---|---|---|---|---|
| `escalation.mode` | enum `auto`, `advisory`, `manual` | `auto` | U C | B | n |
| `escalation.cold_start.t2_min_queries` | int | 30 | U C | B | n |
| `escalation.dwell.min_days`, `.min_queries` | int | 14, 100 | U C | B | n |
| `escalation.demand.window_queries`, `.window_days`, `.min_weak_queries` | int | 100, 30, 10 | U C | B | n |
| `escalation.demand.min_shape_share`, `.min_weak_share` | number | 0.15, 0.25 | U C | B | n |
| `escalation.demand.shapes`, `escalation.probe.bars` | table | spec 06 sections 5.1, 5.2 | U C | B | n |
| `escalation.probe.sample_chunks`, `.per_source_max`, `.pseudo_terms`, `.max_age_days`, `.stale_change_pct` | int | 200, 5, 5, 90, 20 | U C | B | n |
| `escalation.proof.prior`, `.credible_level`, `.promote_min_help`, `.demote_max_help` (the third must exceed the fourth, ESC-010) | number | 1.0, 0.90, 0.10, 0.05 | U C | B | n |
| `escalation.proof.min_nontied` | int | 30 | U C | B | n |
| `escalation.trial.min_coverage`, `.max_days` | number, int | 0.8, 30 | U C | B | n |
| `escalation.pilot.min_hits`, `.min_sources`, `.max_chunks`, `.max_days` | int | 3, 5, 2000, 14 | U C | B | n |
| `escalation.pilot.max_share`, `.max_usd` | number | 0.20, 2.00 | U C | B | n |
| `escalation.breakeven.value_per_success_usd` | number | 0.02 | U C | B | n |
| `escalation.suppress.min_firings`, `.retest_days`, `.retest_change_pct` | int | 100, 30, 20 | U C | B | n |
| `escalation.suppress.max_marginal` | number | 0.02 | U C | B | n |
| `escalation.recommend.ttl_days`, `.decline_cooldown_days` | int | 30, 30 | U C | B | n |
| `escalation.signals.revalidate_days`, `.revalidate_new_golden` | int | 30, 20 | U C | B | n |
| `escalation.review.interval_hours`, `.every_queries` | int | 24, 100 | U C | B | n |
| `conflicts.detection` | enum `free`, `local`, `llm` | derived (CFG-014) | U C Q | B (`llm`: consent key) | y |
| `conflicts.resolution` | enum `auto`, `show_all`, `strict` | `auto` | U C P Q | B | y |
| `conflicts.top_n`, `.pair_cap`, `.sentence_pairs_per_pair`, `.local_time_budget_ms`, `.local_min_pairs`, `.llm_max_groups`, `.withheld_quote_chars` | int | 12, 20, 2, 3000, 6, 5, 200 | U C | B | y |
| `conflicts.pair_min_cosine`, `.pair_min_term_overlap`, `.nli_contradiction_threshold`, `.nli_uncertain_floor` | number | 0.75, 0.40, 0.80, 0.40 | U C | B | y |
| `conflicts.duplicate_jaccard`, `.duplicate_containment` | number | 0.85, 0.90 | U C | B | y |
| `conflicts.scope_keys`, `.authority_classes`, `.authority_rules`, `.date_precedence` | list | spec 08 section 14 | U C | B | y |
| `conflicts.scope_defaults` | table | empty | U C | B | y |
| `conflicts.min_date_confidence`, `.min_confidence`, `.tiebreak_margin` | number | 0.7, 0.6, 0.15 | U C | B | y |
| `conflicts.recency_min_gap_days`, `.corroboration_min_sources`, `.corroboration_margin` | int | 1, 2, 2 | U C | B | y |
| `conflicts.policy.<type>` | list | spec 08 section 6.3 | U C | B | y |
| `conflicts.authority_order`, `.unclassified_authority` | enum | `class_first`, `abstain` | U C | B | y |
| `conflicts.corroboration_on_unresolved`, `.adjudication_order_check` | bool | false, true | U C | B | y |
| `conflicts.adjudication` | bool | false | U C | B (consent key) | y |
| `conflicts.tiebreak` | enum | `off` | U C | B | y |
| `conflicts.tiebreak_weights` | table | 0.4, 0.3, 0.3 | U C | B | y |
| `conflicts.verdict_cache` | bool | true | U C | B | n |
| `conflicts.scope_min_confidence`, `.rule_polarity_min_overlap`, `.nli_entailment_threshold`, `.judge_confidence_cap` | number | 0.6, 0.6, 0.80, 0.9 | U C | B | y |
| `conflicts.rule_context_tokens`, `.corroboration_min_total` | int | 3, 3 | U C | B | y |
| `conflicts.scope_origin_confidence`, `.rule_scores` | table | spec 08 section 14 | U C | B | y |
| `conflicts.polarity_pairs` | list | spec 08, CFL-021 | U C | B | y |
| `conflicts.ruling_quote_chars` | int | 300 | U C | B | n |

### 5.7 `subscriptions`, `evaluation`, `budgets`, `privacy`, `access` (specs 07, 13, 14, 15)

| Key | Type | Default | Layers | Class | Aq |
|---|---|---|---|---|---|
| `subscriptions.default` | list of tables | empty | U | A | y (COR-114) |
| `subscriptions.profile`, `.auto_subscribe_new` | text, bool | unset, true | U | A | y, n |
| `subscriptions.allow_high_trust_overrides` | bool | false | U | A | y |
| `subscriptions.project_file.enabled`, `.max_depth`, `.max_bytes` | bool, int, int | true, 10, 65536 | U | A | y |
| `subscriptions.cards.topics`, `.headings`, `.sample_chunks`, `.max_seconds`, `.min_interval_minutes`, `.brief_chars`, `.refresh_min_changed` | int | 12, 20, 2000, 20, 60, 400, 500 | U | A | n |
| `subscriptions.cards.refresh_fraction` | number | 0.10 | U | A | n |
| `subscriptions.cards.llm_summary` | bool | false | U | A | n |
| `subscriptions.link_advisor.enabled` | bool | true | U | A | n |
| `subscriptions.link_advisor.scan_interval_days`, `.min_chunks`, `.sample_chunks` | int | 7, 200, 500 | U | A | n |
| `subscriptions.link_advisor.min_mentions` | int | 2 | U | A | n |
| `subscriptions.link_advisor.generic_df_max` | number | 0.30 | U | A | n |
| `subscriptions.link_advisor.min_shared_entities` | int | 20 | U | A | n |
| `subscriptions.link_advisor.min_overlap`, `.min_mass` | number | 0.10, 0.10 | U | A | n |
| `subscriptions.link_advisor.context_min_mentions` | int | 5 | U | A | n |
| `subscriptions.link_advisor.context_min_cosine`, `.context_ok_cosine`, `.false_link_share_max` | number | 0.15, 0.30, 0.30 | U | A | n |
| `subscriptions.link_advisor.demand_window_days`, `.demand_min_queries` | int | 30, 10 | U | A | n |
| `subscriptions.link_advisor.demand_min_share` | number | 0.05 | U | A | n |
| `subscriptions.link_advisor.preview_max_queries`, `.preview_time_budget_s`, `.preview_valid_hours` | int | 50, 60, 24 | U | A | n |
| `subscriptions.link_advisor.examples`, `.max_alerts_per_session` | int | 10, 2 | U | A | n |
| `evaluation.log.enabled` | bool | true | U | A | n |
| `evaluation.log.retention_days`, `.rollup_retention_days`, `.agent_label` | int, int, text | 90, 365, empty | U | A | n |
| `evaluation.log.attribution_max_chars` | int | 64 | U | A | n |
| `evaluation.feedback_window_h` | int | 24 | U | A | n |
| `evaluation.signals.requery_window_s`, `.engagement_window_s` | int | 90, 600 | U | A | n |
| `evaluation.signals.requery_jaccard`, `.requery_cosine`, `.min_feedback_rate` | number | 0.5, 0.85, 0.2 | U | A | n |
| `evaluation.shadow.sample_rate`, `.interleave_rate` | number | 0.05, 0.05 | U C | B | n |
| `evaluation.shadow.max_per_day`, `.timeout_ms`, `.min_informative` | int | 200, 5000, 30 | U C | B | n |
| `evaluation.shadow.interleave` | bool | false | U C | B | n |
| `evaluation.shadow.allow_paid` | bool | false | U C | B (consent key) | n |
| `evaluation.golden.draft_count`, `.max_per_source`, `.min_chunk_tokens`, `.leak_ngram_max` | int | 100, 5, 40, 6 | U C | B | n |
| `evaluation.golden.unanswerable_share`, `.leak_overlap_max` | number | 0.15, 0.5 | U C | B | n |
| `evaluation.golden.min_unanswerable_share` | number | 0.10 | U C | B | n |
| `evaluation.golden.mine_requires_feedback` | bool, only `true` accepted (EVL-060) | true | U C | B | n |
| `evaluation.golden.dedup_jaccard`, `.unreviewed_warn_share` | number | 0.8, 0.5 | U C | B | n |
| `evaluation.golden.lexical_bias_min_user` | int | 30 | U C | B | n |
| `evaluation.matching.span_overlap_min` | number | 0.5 | U | A | n |
| `evaluation.stats.window_queries` | int | 100 | U | A | n |
| `evaluation.stats.alpha` | number | 0.05 | U | A | n |
| `evaluation.stats.bootstrap_resamples`, `.min_queries` | int | 10000, 30 | U | A | n |
| `evaluation.stats.noise_margin` | number | 0.05 | U | A | n |
| `evaluation.eval_result_size`, `evaluation.bakeoff.collection_max_chunks`, `.prefix_collection_max_chunks` | int | 20, 20000, 2000 | U | A | n |
| `evaluation.signal_validation.min_auc` | number | 0.65 | U | A | n |
| `evaluation.signal_validation.min_each_class`, `.material_change_pct` | int | 20, 20 | U | A | n |
| `evaluation.judge.both_orders` | bool | true | U | A | n |
| `evaluation.judge.min_check_items` | int | 50 | U | A | n |
| `evaluation.judge.min_kappa` | number | 0.6 | U | A | n |
| `evaluation.judge.accept_unvalidated`, `evaluation.datasets.acknowledged` | bool, list | false, empty | U | A | n |
| `budgets.monthly.cap_usd`, `budgets.delegated.max_items_per_day` | number, int | 0 (none), 0 (none) | U | A | n |
| `budgets.ledger.tolerance_usd` (spec 13, OPS-064) | number | 0.01 | U | A | n |
| `budgets.corpora.<corpus_id>.cap_usd`, `.period` | number, enum `month`, `total` | 0, `month` | U | A | n |
| `budgets.corpora.<corpus_id>.standing.kinds` | list | empty | U | A | n |
| `budgets.corpora.<corpus_id>.standing.usd_per_period`, `.max_job_usd` | number | 0, 0 | U | A | n |
| `budgets.corpora.<corpus_id>.standing.delegated_items_per_day` | int | 0 | U | A | n |
| `budgets.corpora.<corpus_id>.standing.expires` | date | none | U | A | n |
| `budgets.query.max_usd`, `.max_llm_calls` | number, int | 0.10, 50 | U | A | y |
| `budgets.soft_pct` | int | 80 | U | A | n |
| `budgets.consent.overrun_factor` | number | 1.2 | U | A | n |
| `budgets.consent.cpu_heavy_ask_minutes` | int | 30 | U | A | n |
| `budgets.ledger.retention_days` | int | 0 (forever) | U | A | n |
| `privacy.cloud_policy` | enum `ask`, `never` | `ask` | U | S | y |
| `privacy.cli.envelope` | enum `auto`, `always` | `auto` | U | S | n |
| `privacy.prompt.query_timeout_s` | int | 45 | U | S | n |
| `privacy.network.offline` | bool | false | U | S | n |
| `privacy.network.hosts.model_download`, `.catalog`, `.scout`, `.dataset` | list | `security/endpoints.toml` | U | S | n |
| `privacy.network.provider_locality.<name>` | enum `auto`, `local`, `cloud` | `auto` | U | S | n |
| `privacy.network.ca_bundle` | text | none | U | S | n |
| `privacy.injection.exclude_from_llm`, `privacy.originals.flagged_paths`, `privacy.export.rescan` | bool | true, false, true | U | S | n |
| `privacy.export.flagged_originals` | enum `ask`, `deny` | `ask` | U | S | n |
| `privacy.cloud_permission` (per corpus, in the registry) | enum `unset`, `allow`, `local_only` | `unset` | registry | V | n |
| `access.corpora.<corpus_id>.read_only` | bool | false | U | A | y |
| `access.corpora.<corpus_id>.visible_to` | list of text | empty | U | A | y |

Keys of the corpus-keyed families (`budgets.corpora.<corpus_id>`, `access.corpora.<corpus_id>`) live in the user layer, not in `corpus_settings`, and follow a rename (COR-030).

| ID | Requirement |
|---|---|
| CFG-060 | The inventory of section 5 is the key registry's contents. A test (section 12, CFG-905) fails when the registry holds a key this section lacks, or this section lists a key the registry lacks. Keys of a subsystem that has not shipped are absent from the registry until its milestone (section 13). |
| CFG-061 | A key of an owner spec that this section omits is a defect in this file, not a new key. The owner's table decides name, type and default. |
| CFG-062 | `--toolsets` and `RETRELLYSRAG_TOOLSETS` are server arguments, not keys; no `config` call reads or writes them. |

## 6. Validation

| ID | Requirement |
|---|---|
| CFG-100 | The registry records, per key or key pattern: type, enumeration values, minimum and maximum, default (or derived-default rule), allowed layers, the allowed values in a layer where narrower (CFG-039), class, `Aq`, when it takes effect (CFG-007), whether it is restrictive (CFG-116) and its held value, and the owner's validator where the owner has cross-key rules. One code path validates every layer and every writer. |
| CFG-101 | Types are strict (CFG-042). A string for an integer, a float with a fraction for an integer, a boolean for a number, a list of the wrong element type, or an enumeration value not in the list is invalid. Enumerations are exact, lower-case where the owner writes them so. |
| CFG-102 | Default ranges: counts, sizes, durations and `_usd` values are finite and at least 0; `_pct` integers are 0 to 100; shares, fractions, rates, cosines, probabilities and thresholds that the owner writes as a 0-to-1 number are 0 to 1. The registry carries tighter bounds where the owner's text gives them (for example `ingest.chunk.overlap_tokens` at most 10% of the target, TIR and ING text). Spec 12 states no per-key bound the owners do not (open point 9). |
| CFG-103 | A cross-key rule of an owner (for example a standing budget's kinds being known job kinds, or `ingest.chunk.overlap_tokens` against `target_tokens`) is evaluated on the effective values the write would produce, not on the written value alone. Spec 02 owns one such rule in M0 (STO-199): `data.worker.lapse_s` is at least 3 `[CAL]` times `data.worker.heartbeat_s`. A write that would break it is refused with `CFG_VALUE_INVALID`. At load, when the effective pair breaks it, the values of both keys from the highest layer that sets either are ignored with `CFG_KEY_IGNORED`, reason `invalid_value`, and the layer below supplies them (CFG-110). |
| CFG-104 | Placeholder segments are checked as CFG-043. A `<corpus_id>` that names no corpus the context can see is `COR_CORPUS_NOT_FOUND` at write; at load it is a stale key reported by `doctor` (COR-032), not an error. |
| CFG-105 | `data.approvals.preapproved_tools` holds names of tools the catalog marks as gated (master section 11) other than `config`, `ruling_save` and `ruling_revoke`, and other than tools whose only gated actions are destructive (MST-134, D-054). Other names are ignored with notice `CFG_KEY_IGNORED`, reason `invalid_value`. Whatever the list holds, a pre-approval never covers what MST-134 excludes: every destructive action, the cloud permission, an export of originals flagged as holding a secret or of text in which the export's rescan found secrets (SEC-102, SEC-291), a `config` write, `ruling_save` and `ruling_revoke`. |

### 6.1 At load

| ID | Requirement |
|---|---|
| CFG-110 | Loading never aborts on one bad key. For each key found in a layer, in order: an unknown key is **unknown**; a key outside its allowed layers is **wrong layer**; a value that fails validation is **invalid value**. The value of such a key is not applied, so the layer below supplies the effective value, except for a restrictive key, which CFG-116 and CFG-117 hold. Notice `CFG_KEY_IGNORED` (once per session per key and layer) carries `key`, `layer` (`user`, `corpus` or `project`) and `reason` (`unknown`, `wrong_layer`, `invalid_value`) and never the value. From M1, a key in a project file that spec 07 section 9 does not list raises `COR_PROJECT_KEY_IGNORED` instead (COR-091), so in layer `project` this notice has only the reason `invalid_value`. |
| CFG-111 | An unknown key in `config.toml` or `corpus_settings` is retained: a rewrite keeps it, so a file written by a newer version survives an older one. `doctor` and `config explain` list it. |
| CFG-112 | A `config.toml` that does not parse is `CFG_FILE_INVALID` (notice). Every key of the layer that is not restrictive is then treated as absent. A restrictive key is not: defaults can be looser than a person's setting (a dropped `privacy.network.offline = true`, a dropped cap or access rule), so the restrictive keys are held as CFG-116 to CFG-119 say. Writes to the file are refused until it parses (CFG-047). The same code is an error, not a notice, where a write or a tool call is refused because of the file (CFG-113, CFG-260). |
| CFG-113 | Exception to CFG-112: if the unparseable file is the one at the default data-home location and neither `--data-home` nor `RETRELLYSRAG_HOME` is set, the server cannot tell whether it held a `data.home` redirect. It does not create a registry in that directory. The server starts without a data home and every tool returns `CFG_FILE_INVALID` (retryable false, hint: fix or remove the file, or set `RETRELLYSRAG_HOME`). |
| CFG-114 | A `.retrellysrag.toml` is validated by spec 07 (COR-090, COR-091). Its two configuration keys are validated by this file's rules and an invalid value is ignored with `CFG_KEY_IGNORED`, layer `project` (COR-091). |
| CFG-115 | On POSIX, a `config.toml` writable by group or others causes `data.approvals.preapproved_tools` to be ignored for that run and notice `SEC_PERMISSIONS_LOOSE` (SEC-192). On Windows `doctor` reports the principals with access (SEC-221). No other key is affected. |

**Failing closed.** Falling back to a default is safe only when the default is the stricter value. For the keys below it is not: a person's `offline = true`, `cloud_policy = never`, cap or access rule would vanish with a broken file or one mistyped value. A **restrictive key** is a key whose absence, or whose default, allows what a person's value would stop.

| Group | Restrictive keys | Held value while no valid value exists |
|---|---|---|
| Network | `privacy.network.offline`; `privacy.network.hosts.*`; `privacy.network.provider_locality.<name>`; `privacy.network.ca_bundle` | `offline` true; host lists empty; locality `cloud`; an unreadable bundle refuses every connection that purpose would make |
| Cloud | `privacy.cloud_policy` | `never` |
| Other privacy | `privacy.injection.exclude_from_llm`, `privacy.originals.flagged_paths`, `privacy.export.flagged_originals`, `privacy.export.rescan` | true, false, `deny`, true |
| Spend | every key of `budgets.*` | No spend for the scope the key governs: all paid and host-delegated work and every reservation for a monthly or delegated key; of that corpus for `budgets.corpora.<id>.*`; of queries for `budgets.query.*`. A cap of 0 means no cap (OPS-053), so the held value is "no spend", never 0 |
| Access | `access.corpora.<id>.read_only`, `.visible_to` | `read_only` true; hidden from every profile (the CLI owner view of COR-304 still sees it) |
| Ingest security | `ingest.secrets.*`, `ingest.injection.*`, `ingest.limits.max_archive_*`, `ingest.url.allow_private` | Ingestion, sync and URL fetching of the corpus (every corpus when the key is at the user layer) are refused; search and reads continue |
| Files and models | `data.permissions.enforce`, `models.verify_on_load` | true, `hash` |

Keys that only loosen (`data.approvals.preapproved_tools`, `models.licence_overrides`, `models.custom_code_allowlist`) are not restrictive: absent means nothing is pre-approved or allowed. The per-corpus cloud permission is in `registry.db`, not in a file, and is unaffected.

| ID | Requirement |
|---|---|
| CFG-116 | The registry flags each restrictive key and records its held value (CFG-100). The set is the table above, and every key of class S is in it. A key is **held** when its value cannot be read: the `config.toml` does not parse or cannot be read (CFG-112, CFG-351), or the key's value in any layer is invalid (CFG-110, CFG-352). A held key takes the stricter of its held value and any valid value another layer gives. |
| CFG-117 | While a restrictive key is held, no action runs that its held value would stop: no call to a provider that is not on loopback, no paid or host-delegated job, step or reservation, no network connection for a purpose that `privacy.network.*` governs (model download, catalog, scout, dataset fetch, URL ingestion), no export that includes flagged originals, and no write to a corpus (ingestion, sync, configuration, removal) that an access rule or a budget could have blocked. Work that no restrictive key governs continues: local search over the corpora CFG-119 allows, local models already on disk, `free` jobs, `config get` and `explain`, `status` and `doctor`. A refused tool call returns `CFG_SETTING_HELD` (retryable false; hint: fix the named key or `config.toml`) and names the key; a paid step inside a query is skipped with notice `CFG_SETTING_HELD`, and the query does not fail (CFG-350). |
| CFG-118 | A running process keeps the last user layer it read successfully. While a restrictive key is held, the process applies that key's value from the kept layer, not the held value; the held value of CFG-116 applies only where the process has no valid value, which is a process that starts with a broken file. The kept value is the key's effective value in the last snapshot of the configuration that parsed as a whole: its table merges, defaults and the derived defaults computed from that snapshot, not only the values the user layer stated, so a held key never loosens while another key changes (D-105). The snapshot is the last one whose user layer parsed as TOML; a key that was itself held in that snapshot keeps the value it had there. Where other layers exist (M1), the kept value takes the held value's place in CFG-116's rule: the stricter of the kept value and any valid value another layer gives applies. |
| CFG-119 | **Access rules unreadable.** With no valid value for `access.corpora.*` the server cannot tell which corpora a profile may see. Until it can, `search` and the other tools that read corpora return `CFG_SETTING_HELD`, and `corpus_list` lists none; the CLI owner view and `doctor` still work (D-062). `status`, `doctor` and the session-start hook show the error (`CFG_FILE_INVALID` or the key's `CFG_KEY_IGNORED`) with the held keys and the actions blocked, with no value of a key. |

### 6.2 At write

| ID | Requirement |
|---|---|
| CFG-120 | Every writer validates a write before it applies it, so an invalid value is never written. |
| CFG-121 | Errors: unknown key `CFG_KEY_UNKNOWN`, with up to 3 `[CAL]` nearest known key names in `detail.suggestions`; invalid value `CFG_VALUE_INVALID`, with the expected type or range in `detail.expected`; key not writable by this writer or in this layer `CFG_KEY_NOT_WRITABLE` (the `config` tool's order is CFG-251). The three codes are not retryable. |
| CFG-122 | A write of a fixed key (`ingest.chunk.tokenizer`, `corpus_uid`) returns `COR_KEY_FIXED` (COR-003), from every writer. The fixed-key check comes before the registry, class, layer and value checks (CFG-251), so `corpus_uid`, which is not a registry key, returns `COR_KEY_FIXED` and not `CFG_KEY_UNKNOWN`, and `ingest.chunk.tokenizer` returns it and not `CFG_KEY_NOT_WRITABLE`. It applies from M1, when the first fixed key exists. |
| CFG-123 | A value written to a key outside the credential-reference keys is scanned with spec 15's secret rules. A match is refused with `CFG_VALUE_INVALID`, reason `secret_suspected`, with no part of the value in the message. A `credential_ref` that is not of the forms of MOD-040 is `CFG_VALUE_INVALID`. |
| CFG-124 | A gated write validates before it asks for approval, so a person is never asked to approve a value that would be refused. After approval the write validates again against the state at that moment (OPS-083). |

## 7. `config explain`

| ID | Requirement |
|---|---|
| CFG-150 | `explain` on a key returns spec 10's `key`, `effective` and `layers`, plus: `source` (the layer that supplied `effective`); `type`; `default` (or `derived`: the rule of CFG-014); `allowed_layers`; `writers` (the names of section 8); `affects_queries`; `read_only` and, when true, `owner` (the tool) and `reason`; `process_setting` (`argument` or `environment`, its name, and whether it is set) where section 4 applies; `takes_effect` (CFG-007); `restrictive` and, when the key is held, `held: true` (CFG-116). `ignored` and `project_may_override` are CFG-154 and CFG-151. |
| CFG-151 | `layers` lists every layer the key may be held in, from most specific to least, each as `{layer, present, value}`. Layer names are `default`, `user`, `corpus`, `project`, `call`. The `config` tool never reads the project file or a call (spec 10), so it lists `default`, `user` and, with `scope = corpus`, `corpus`. For `query.depth` and `conflicts.resolution` it adds `project_may_override: true`. The CLI's `explain`, run in a project directory, also lists `project`. |
| CFG-152 | `explain` never returns a file path, a directory, the resolved data home, or the text of any file. Layer names stand for locations. A text value passes spec 15's redaction (`redact`) before it is returned. A credential value never appears, because none is stored (CFG-032, MOD-043); a `credential_ref` is shown as the reference. |
| CFG-153 | `explain` and `get` on a prefix ending in `.` return the keys below it, at most 200 `[CAL]` per call, with `truncated` true and `next_cursor` set when more exist (API-031, API-052). Placeholder families list only entries that exist. |
| CFG-154 | `explain` lists a key found in a layer but ignored (CFG-110) as an entry with `ignored: true` and the reason, so a person can find why a value had no effect. |
| CFG-155 | **Read-only entries.** These keys exist only for reading and are listed by `get` and `explain`: `subscriptions.profiles.<name>` (description, `inherit`, entries, `exclude`; spec 07 section 10), `subscriptions.groups.<name>` (members, `excluded_names`, description; spec 07 section 12), `privacy.cloud_permission.<corpus_id>` (value and decision time), the corpus's fixed facts (CFG-037). Their layer name is `registry` or `corpus`; `set` and `unset` return `CFG_KEY_NOT_WRITABLE` naming the owner (CLI `profile`, `link_groups`, spec 15's flow and `privacy set`, `corpus_create`). |
| CFG-156 | Corpus-keyed entries (`access.corpora.<id>`, `budgets.corpora.<id>`, `privacy.cloud_permission.<id>`, entries of profiles, groups and `subscriptions.default` that name a corpus) are returned only for corpora the context can `see`. Others are omitted from a prefix listing and are `CFG_KEY_UNKNOWN` on an exact read, so a hidden corpus is indistinguishable from a missing one (COR-300). `config explain` carries the sentence of SEC-200 word for word (PLG-083). |

## 8. Who may write what

Codes: **file** the project file (a person edits it); **cc** `corpus_configure`; **tool** the owning tool; **config** the `config` tool, which needs approval on each write (MST-134, OPS-039); **CLI** the `retrellys config` command and the other CLI commands, at an interactive terminal.

| Class | Key groups | file | cc | tool | config | CLI |
|---|---|---|---|---|---|---|
| A | User-level keys of section 5 (`data` except below, `hardware` except plugin keys, `providers`, `models` except assignment, `query`, `subscriptions`, `evaluation` user keys, `budgets`, `access`, `ingest.originals.warn_bytes`, `ingest.origin.*`, `ingest.locator.*`), except the next row | no | no | no | yes, scope user | yes |
| A, `query.depth` | `query.depth` (user key with a project-file form: `fast` or `auto`, CFG-039) | yes, by a person editing the file | no | no | yes, scope user | yes |
| B | Per-corpus keys (`escalation`, `conflicts`, the tuning keys of `tiers`, non-security `ingest`, `evaluation.shadow.*`, `evaluation.golden.*`, `ingest.originals.store`, `ingest.history.*`) | `conflicts.resolution` only | yes, scope corpus | `ingest` writes `ingest.sources` | yes, either scope | yes |
| B, consent keys | `conflicts.detection = llm`, `conflicts.adjudication = true`, `evaluation.shadow.allow_paid` | no | only with consent by elicitation in the same call (COR-063) | no | yes | yes |
| S | Security keys: `ingest.secrets.*`, `ingest.injection.*`, `ingest.limits.max_archive_*`, `ingest.url.allow_private`, `privacy.*` (except registry value), `data.permissions.enforce`, `models.verify_on_load` | no | no (SEC-002) | no | yes | yes |
| T | `tiers.tier`, `tiers.switches.*` | no | no | `tier_set` | no | yes (as `tier_set`) |
| T | `tiers.pin` | no | no | `tier_pin`, and `tier_set` with `repin` | no | yes |
| T | `models.assign.*`; for `embed` at scope corpus the corpus's `embed_assignment` (CFG-037) | no | no | `model_assign` (M3) | no | yes; before M3 the only writer (spec 09 section 17) |
| F | `ingest.chunk.tokenizer` | no | no | `corpus_create` at creation | no | no |
| L | `data.approvals.preapproved_tools`, `data.home` | no | no | no | no (`CFG_KEY_NOT_WRITABLE`) | yes, by hand edit also |
| P | `hardware.detected`, `hardware.timings`, `tiers.t1.convex_alpha` | no | no | `fusion_calibrate` for the last | no | `unset` only |
| V | `privacy.cloud_permission`, profiles, groups | no | `local_only` or `unset` only | spec 15 flow, `link_groups` | no | `privacy set`, `profile` |

| ID | Requirement |
|---|---|
| CFG-200 | No writer other than those the row names may write the key. `corpus_configure` returns `COR_KEY_ELSEWHERE` for a key of another writer (COR-060). The `config` tool returns `CFG_KEY_NOT_WRITABLE` with `detail.owner` naming the writer. |
| CFG-201 | A project file cannot hold, and a per-call parameter cannot set: an approval or pre-approval, a budget, a custom-code allow-list entry, an access rule, a provider, a credential reference, a path, a model, or any security key (MST-134, COR-091, COR-092, SEC-002, SEC-192). A test places each in a project file and expects notice `COR_PROJECT_KEY_IGNORED` (COR-091) and no effect. |
| CFG-202 | The security keys are written only by a person: the `config` tool with approval on every write, or the CLI. An injected agent can ask; it cannot change one. |
| CFG-203 | `data.approvals.preapproved_tools` and `data.home` are never written by any tool call, including `config`, which returns `CFG_KEY_NOT_WRITABLE`. They change only with the CLI at an interactive terminal, or by editing `config.toml`. The user writes `data.home` with `retrellys setup --data-home` at a terminal; the setup skill shows the command and does not run it (STO-011, PLG-051). |
| CFG-204 | A pre-approval never covers the `config` tool: a `config` write is always confirmed by a person, because OPS-039 requires a person to approve every write of a budget and SEC-002 every write of a security key. A `config` entry in `preapproved_tools` is ignored (CFG-105). So is an entry for `ruling_save` or `ruling_revoke`: a person approves every ruling (CFL-140). |
| CFG-205 | The CLI confirms every write at an interactive terminal, showing the key, layer, old value and new value. It has no `--yes` flag (SEC-197). Without a terminal it does not write: it records a pending approval and exits 3 with `OPS_APPROVAL_NEEDS_TERMINAL` (PLG-313). A key of class L is never queued this way; without a terminal its write is refused outright with the same code and exit 3 (PLG-270). |
| CFG-206 | A write of a corpus-layer key, or of a key named by a corpus (`budgets.corpora.<id>.*`), needs `write_settings` on the corpus (spec 07 section 13); a read needs `see`. `read_only` blocks the write with `COR_CORPUS_READ_ONLY`, except a write of an `access.corpora.*` key, which a read-only rule never blocks (COR-303). |
| CFG-207 | `subscribe` and `unsubscribe` write no configuration. The default set changes only by `corpus_create` (adding a corpus when `subscriptions.auto_subscribe_new` is true), a rename, a delete, the `config` tool or the CLI (COR-143). |

## 9. The `config` tool

Spec 10 gives the parameters: `action` (`get`, `explain`, `set`, `unset`), `key`, `value`
(for `set`), `scope` (`user` or `corpus`, default `user`) and `corpus` (with scope
`corpus`). It is an `admin` tool. Reads need no approval; `set` and `unset` are gated
(master section 11).

| ID | Requirement |
|---|---|
| CFG-250 | `get` returns `{key, value, layer}` for the effective value at the scope: with scope `user` the user layer over the default, with scope `corpus` the corpus layer over both. `layer` is the layer that supplied it. A key with no value and no default returns `value: null`, `layer: default`. |
| CFG-251 | **Write validation order**, after the schema check of API-017: (1) the corpus for scope `corpus` exists and the context has the access of CFG-206; (2) the key is not fixed (`COR_KEY_FIXED`, CFG-122); this check comes first among the key checks and applies to a fixed key that is not in the registry (`corpus_uid`) and to one that is (`ingest.chunk.tokenizer`), so a fixed key never returns `CFG_KEY_UNKNOWN` or `CFG_KEY_NOT_WRITABLE`; (3) the key is in the registry (`CFG_KEY_UNKNOWN`); (4) the key is writable by this writer in this scope: class (section 8) and allowed layers, else `CFG_KEY_NOT_WRITABLE` with `detail.reason` `class`, `layer`, `scope` or `owner`; (5) the value validates (CFG-101 to CFG-103, CFG-123). The embedder assignment keys (CFG-037) are answered with `CFG_KEY_NOT_WRITABLE`, reason `owner`, right after step 2 and before step 3. Step 4 checks, in this order: class (reason `class`), scope (reason `scope`), then layer (reason `layer`): first a key under a prefix the corpus layer never holds (CFG-036), then a key whose allowed layers lack the target layer. The corpus-layer write check that every writer shares (CFG-100) makes, in this order: step 2, the assignment-key answer, step 3, the layer part of step 4 (the barred prefix, then the allowed layers) and step 5. It does not make the class and scope checks of step 4. The writer makes them (the `config` tool, M1 phase P6) for a key that is not fixed, not an assignment key and in the registry, before it calls the shared check, so they come after steps 2 and 3 and before the layer part and step 5, and the order above holds without a second copy of it in the `config` tool. Scope `corpus` for a key with no `C` layer is `CFG_KEY_NOT_WRITABLE`, reason `scope`; scope `user` for a key with no `U` layer likewise. |
| CFG-252 | A `set` whose value equals the layer's current value, and an `unset` of an absent value, return success with `changed: false`, ask for no approval and write no audit event. |
| CFG-253 | Every other `set` and `unset` is a gated action (MST-131). The elicitation message names the key, the scope, the old and new values each cut to 200 characters `[CAL]`, whether the key affects queries, and, for a security key, the line "this changes a security setting". A credential-bearing key shows only that it changes. From M4, a `set` that enables a consent key (`conflicts.detection = llm`, `conflicts.adjudication = true`, `evaluation.shadow.allow_paid = true`) adds the owner's consent text to the same message (the per-query cost estimate, CFL-043; EVL-170), and the person's approval of the write is also the standing consent of COR-063: one prompt, not two. On a host without elicitation the call records a pending approval (OPS-080) and returns `approval_id`; `retrellys approve` applies exactly the stored parameters (OPS-083). Declining returns `OPS_CONSENT_DECLINED`. |
| CFG-254 | **Apply.** Scope `user`: the lock-and-replace write of section 3.5. Scope `corpus`: one `corpus.db` transaction that writes or deletes the row and, when `Aq = y`, raises the epoch with reason `settings:<key>` (COR-061). The in-process view reloads at once; other processes see the change at their next resolution (CFG-007). |
| CFG-255 | A user-scope write of an `Aq = y` key raises no epoch, because it names no corpus. It changes `settings_fingerprint` (CFG-015), so no cached package computed before it is returned after it. |
| CFG-256 | Keys that change what a stored document looks like (security `ingest.*` keys, chunk size, special-object toggles) do not re-process anything. They mark versions `stale_processing` as their owners say (ING-045, SEC-045, SEC-064) and reprocessing runs on request. The result says so in `notes`. |
| CFG-257 | `set` and `unset` return `{key, scope, old, new, changed}`, plus `epoch_raised` and `approval` as in API's `Approval` type. `old` and `new` are cut to 200 characters `[CAL]` (COR-065). For a key under `providers.*.credential_ref` they are the reference strings. |
| CFG-258 | Each applied write writes one audit event `config.write` (OPS section 7) with the key, scope, the corpus where there is one, the old and new values each cut to 200 characters `[CAL]` (COR-065), the actor and the approval kind. A refused or declined write is recorded with outcome `refused` or `declined` (OPS-090). A key under `data.approvals`, `budgets`, `privacy` or `access` uses the same action. Reads are not audited. |
| CFG-259 | The tool emits one telemetry event per call (MST-110, stage `config`) with action, outcome and latency, and no value. |
| CFG-260 | Error codes of the tool: `CFG_KEY_UNKNOWN`, `CFG_VALUE_INVALID`, `CFG_KEY_NOT_WRITABLE` (spec 10), plus `CFG_FILE_INVALID` (user file does not parse, or the written key's path crosses a value in the file that is not a table, for example `data = 5` when `data.home` is written), `CFG_WRITE_BUSY` (lock not taken in time; retryable), `CFG_WRITE_FAILED` (file system refused the write; not retryable; the old file is intact), `COR_CORPUS_NOT_FOUND`, `COR_CORPUS_READ_ONLY`, `COR_KEY_FIXED`, `OPS_CONSENT_DECLINED`. Error and notice code `CFG_SETTING_HELD` (CFG-117; retryable false) is returned by the tools that a held key stops, not by `config`. Notice codes of this file: `CFG_KEY_IGNORED`, `CFG_ENV_INVALID`, `CFG_FILE_INVALID`, `CFG_SETTING_HELD`. Each carries `retryable` and `hint` (MST-100). |
| CFG-261 | The CLI command `retrellys config` offers the four actions with the results of the tool, except that it also writes the keys the tool refuses: class T keys (as `tier_set`, `tier_pin` or `model_assign`, so before M3 it assigns the embedder), class L keys, and `unset` of class P keys; it confirms each write at a terminal (CFG-205). Spec 11 owns its syntax (section 11.2). |

## 10. Keys the plugin writes itself

| Key | Layer | Written when | Writer |
|---|---|---|---|
| `hardware.detected` | user | At setup, and when the hardware fingerprint changes (MOD-052) | Hardware detection |
| `hardware.timings.<role>.<model_fingerprint>` | user | After a timing run (MOD-062) | Timing run |
| `data.home` | default-location file | When the setup prompt redirects the data home (STO-011) | Setup, via the CLI |
| `providers.<name>.*` | user | When setup defines a provider. The typed key goes to the credential store only (MOD-042) | Setup, via the CLI |
| `subscriptions.default` | user | A new corpus is added when `subscriptions.auto_subscribe_new` is true (COR-010); a rename rewrites the entry; a delete removes it (COR-030, COR-042) | `corpus_create`, lifecycle code |
| `access.corpora.<id>`, `budgets.corpora.<id>` | user | Rename exception (CFG-304): a rename moves the key to the new id (COR-030); `doctor` moves stale keys with a person's confirmation (COR-032) | Lifecycle code, `doctor` |
| `tiers.tier`, `tiers.switches.*`, `tiers.pin` | corpus | A tier change by the escalation engine, in its settings transaction (ESC-003) | `tier_set`, `tier_pin`, escalation |
| `tiers.t1.convex_alpha` | corpus | After `fusion_calibrate` (TIR-072) | Spec 04 |
| `ingest.chunk.tokenizer` | `corpus_meta` | At creation, fixed (COR-003) | `corpus_create` |
| `embed_assignment` (corpus layer of `models.assign.embed.*`, CFG-037) | `corpus_meta` | At the first pick (MOD-070) and at an approved embedder swap (MOD-152); before M3 by the CLI | `corpus_create`, `model_assign`, CLI |

| ID | Requirement |
|---|---|
| CFG-300 | A plugin write goes through the same registry, validation and file write path as a tool write (CFG-045 to CFG-047, CFG-100). It needs no approval where the owner spec defines the action as automatic. It never writes a key of class S, the content of a budget or an access rule, or `data.approvals.*`; the one exception is the rename of CFG-304. |
| CFG-301 | `hardware.detected` and `hardware.timings` are tables the plugin owns. A person may delete them with the CLI to force a new detection or timing run. The plugin never writes `hardware.profile`: that key is the person's override (MOD-051). |
| CFG-302 | A plugin write of a user-layer key logs at info with the key and writer; it writes no `config.write` audit event unless the key falls under `data.approvals`, `budgets`, `privacy` or `access`, which the plugin never writes except as CFG-304 says. Corpus-layer plugin writes are audited by the owning tool's action (`tier.set`, `tier.pin`, `model.assign`). |
| CFG-303 | Plugin-written values are ordinary values to the reader: `explain` shows them with their layer and the writer's name from this table. |
| CFG-304 | **Rename exception (MST-134, OPS-039).** Rename code (COR-030) and `doctor` (COR-032) may move the keys `access.corpora.<old_id>.*` and `budgets.corpora.<old_id>.*` to `<new_id>`, in one `config.toml` write (CFG-045). The move changes only the `<corpus_id>` segment: no value, cap, rule or list entry is added, removed or altered, and a move that would overwrite an existing `<new_id>` key is refused. The rename writes no `config.write` event; the `corpus.rename` event (OPS section 7) records each key moved. A `doctor` move asks a person to confirm at a terminal first and writes one `config.write` event per key moved. If the write fails, COR-032 applies: the old keys still resolve through the alias. |

## 11. Failure behaviour and logging

| ID | Requirement |
|---|---|
| CFG-350 | A configuration problem never fails a query (MST-102). A bad key falls back to the layer below with a notice. The only failures are CFG-113 (data home unknown), a write refused by CFG-121 to CFG-123 or CFG-251, and the tool calls that a held restrictive key stops (CFG-117, CFG-119, from M1); a query still runs, and skips the step that a held key stops. |
| CFG-351 | The data home's `config.toml` missing is not an error. A `config.toml` that cannot be read for permission reasons is treated as unparseable (CFG-112), so its restrictive keys are held (CFG-116). |
| CFG-352 | A `corpus_settings` row that fails validation or names an unknown key is treated as in CFG-110, with the corpus named in the notice; a restrictive key in it is held (CFG-116). A `corpus_settings` read failure is the corpus database's own failure (spec 02) and fails that corpus's operation only. |
| CFG-353 | The resolver never touches the network or a model. A warm resolution of one key takes under 5 ms `[CAL]` (the bound of COR-115) and makes one `stat` of `config.toml`; it reads the file again only when the size or modification time changed. |
| CFG-354 | Loading logs at info the count of keys read per layer. Each ignored key logs at warning with key, layer and reason. Each write logs at info with key, scope, actor and outcome. No log line holds a value of a key under `providers`, `privacy` or `access`, a path, or any text from a document (the log rule of EVL-017 applies from M1). Debug level adds the layer trace of one resolution. |
| CFG-355 | Notices carry codes of the prefix `CFG` and appear once per session per cause (MST-083, MST-201). |

## 12. Conformance tests

Each test is written before the code it covers (CLAUDE.md rule 3) and names the requirement it verifies. A test runs in the milestone of the requirements it names (RDM-101): CFG-901, CFG-904, CFG-905, CFG-911, CFG-912 and CFG-919 verify only M0 requirements and run at M0 (with later keys added to CFG-905 and CFG-919 as they enter); the others run at M1, and the parts of CFG-900, CFG-903 and CFG-906 that name only the default and user layers run at M0.

| ID | Requirement |
|---|---|
| CFG-900 | Layer order: the same key set in all five layers returns the call value; removing layers one by one returns each lower value (CFG-001, CFG-002, CFG-005). |
| CFG-901 | Merge: scalar replace, list replace, table leaf merge, `unset` returns the lower layer (CFG-010 to CFG-013). |
| CFG-902 | Project whitelist: every other root and every approval, credential and security key placed in a project file is ignored with `COR_PROJECT_KEY_IGNORED` (CFG-004, CFG-201). |
| CFG-903 | Arguments and variables: precedence for each row of section 4; offline true from any source and never loosened; invalid `RETRELLYSRAG_OFFLINE` fails closed; `data.home` in a redirected home ignored (CFG-051 to CFG-053). The offline source combination is tested with the file key from M1, when `privacy.network.offline` is in the registry. |
| CFG-904 | Key syntax: every switch name of master 6.2 round-trips through TOML, JSON and the canonical form as `tiers.switches."<switch>"` (CFG-040 to CFG-042). |
| CFG-905 | Registry completeness: registry and section 5 list the same keys; each has a type, default, layers and class; every `[LIT]` and `[CAL]` default parses in its type (CFG-060, CFG-100). |
| CFG-906 | Validation: a table-driven test of a wrong type, out-of-range, unknown enumeration and placeholder per key class; the three error codes; no write on failure (CFG-101 to CFG-104, CFG-121). |
| CFG-907 | Writer matrix: each row of section 8 against each of the five writers (project file, `corpus_configure`, owning tool, `config` tool, CLI) returns success or the stated error; `corpus_configure` refuses security and tier keys; the `config` tool refuses tier, model, L, P and V keys; the CLI writes class T keys before M3 and class L keys, and `unset`s class P keys (CFG-200 to CFG-204, CFG-261). |
| CFG-908 | `preapproved_tools`: refused by `config`; ignored in a project file; ignored on a group-writable POSIX file; `config`, `ruling_save` and `ruling_revoke` in the list are ignored (CFG-105, CFG-115, CFG-203, CFG-204). |
| CFG-909 | Approval: a `config` set on a host with elicitation asks once; without it, returns a pending approval and writes nothing until `retrellys approve`; a no-op asks nothing (CFG-252, CFG-253). |
| CFG-910 | Epoch: a corpus-scope write of an `Aq = y` key raises the epoch in the same transaction with reason `settings:<key>`; an `Aq = n` key does not; a user-scope write changes `settings_fingerprint` (CFG-015, CFG-254, CFG-255). |
| CFG-911 | File writes: comments, order and unknown keys survive; a crash between temporary file and rename leaves the old file; two concurrent writers both succeed in turn (CFG-045 to CFG-047, CFG-111). |
| CFG-912 | Broken files: unparseable `config.toml` gives defaults for the keys that are not restrictive, and a notice; at the default location with no argument it gives CFG-113; a bad key falls back to the layer below (CFG-110 to CFG-113). |
| CFG-913 | `explain`: result holds layer names, never a path, credential value or secret-like text; the fields of CFG-150; ignored keys listed; the read-only entries refuse writes (CFG-150 to CFG-155). |
| CFG-914 | Access: a hidden corpus's keys are absent from prefix listings and unknown on exact reads; `read_only` blocks a corpus-scope write but not an `access.*` write (CFG-156, CFG-206). |
| CFG-915 | Audit: each applied, refused and declined write writes one `config.write` event with values cut to 200 characters `[CAL]` and no credential value (CFG-258). |
| CFG-916 | Fail closed: for each group of the CFG-116 table, with a broken file and with one invalid value, at process start and in a running process, none of the actions of CFG-117 runs (no provider call, no spend, no network purpose, no blocked write); local search and `free` jobs run; `status` and `doctor` show the error and the held keys; a running process keeps the last valid values (CFG-116 to CFG-119). Before M1 the test uses a test-only restrictive key. |
| CFG-917 | Process settings: an invalid `RETRELLYSRAG_FORMAT`, `_DEFAULT_PROVIDER` or `_TOOLSETS` behaves as CFG-057 says; the hook's data-home order is CFG-056; the CLI ignores `CLAUDE_PLUGIN_OPTION_*` (CFG-055). |
| CFG-918 | Rename: a rename moves `access.corpora.*` and `budgets.corpora.*` keys without changing a value, refuses a move onto an existing key, and writes the audit events of CFG-304. |
| CFG-919 | Takes effect: a key of each row of the CFG-007 table, written while a connection, job or process is running, changes nothing for it until the stated point. |

## 13. Milestones (D-041)

A requirement goes in the earliest milestone whose capabilities it needs (RDM-101), and a key enters the registry in the milestone of the subsystem that reads it (CFG-060; spec 16 and the owners' milestone tables). Where an M0 requirement mentions a later capability, the text says the later part applies "from M1".

| Milestone | Delivers |
|---|---|
| M0 | Key registry and validation; default and user layers; reading `config.toml`; file write path (CFG-001, 002, 007 to 014, 030 to 031, 040 to 053, 055, 057, 060, 061, 100 to 104, 106 to 113, 120, 121, 350, 351, 353 to 355); the arguments and variables of section 4 for the data home, toolsets, offline (argument and variable only) and CLI output; the `data.*` keys of spec 02's M0 parts. Derived defaults and restrictive keys are tested with test-only keys |
| M1 | Corpus layer through `corpus_settings` (with `corpus_create`, `corpus_configure`); project file layer; per-call parameters; `settings_fingerprint`; the `config` tool and `config explain` (CFG-054, 123 to 124, 150 to 156, 200 to 261); `retrellys config`; plugin writes (section 10); fail-closed holding (CFG-116 to CFG-119); the hook's data-home order (CFG-056). Keys: the other `data.*`; `hardware.*`; `ingest.*` except the M7 keys; `tiers.tier`, `tiers.t0.*`, `tiers.t1.*` except calibration; the M1 parts of `query.*`, `evaluation.log.*`, `.signals.*`, `.golden.*`, `.matching.*`, `.stats.*`, `.eval_result_size`; `subscriptions.*` except `link_advisor`; `access.*`; the security keys of spec 15 M1 (`privacy.network.offline`, `.hosts.*`, `.ca_bundle`, `privacy.injection.*`, `privacy.originals.*`, `privacy.export.*`, `data.permissions.enforce`, `models.verify_on_load`, `ingest.secrets.*`, `ingest.injection.*`, `ingest.limits.max_archive_*`, `ingest.url.allow_private`); the M1 `models.*` keys (embed assignment, download, timing, embed batches); read-only profile entries |
| M2 | `conflicts.*`; `tiers.switches`, `tier_set`, `tiers.t2.*`; `models.provenance`; the M2 parts of `query.*` (rerank, confidence, deeper steps); `data.neardup.max_clusters`; the consent-key refusal of COR-063 |
| M3 | `escalation.*`; `tiers.pin`; `tiers.t1.convex_*` and `.alpha_step`; `evaluation.shadow.*` (not `allow_paid`), `.signal_validation.*`, `.bakeoff.*`; `models.assign` through `model_assign`; the other `models.*` keys of spec 09 M3 (catalog, scout, bake-off, fit, backfill, licence and custom-code lists) |
| M4 | `providers.*`; `models.calls.*`, `.work.*`, `.estimate.*`; `budgets.*`; `query.budget.*`, `query.answer.*` for synthesis; `tiers.t3.*`, `tiers.lazy.*`, `tiers.cache.*`; `privacy.cloud_policy`, `privacy.prompt.*`, `privacy.network.provider_locality.*`; `evaluation.judge.*`, `evaluation.shadow.allow_paid`; `subscriptions.cards.llm_summary`; the cloud-permission flow; the consent text of CFG-253. `privacy.cloud_permission` entries are read-only in `explain` until M4 |
| M5, M6 | `tiers.t4.*`, `subscriptions.link_advisor.*` and group entries in `explain` (M5); `tiers.t5.*` (M6) |
| M7 | Layout, OCR, watch and schedule keys enter the registry and take effect |

The `CFG` rows of the requirement map in spec 16 section 11 must agree with the milestone of each requirement above (section 14).

## 14. Needs from other specs, and how they are met

| Need | From | Met by |
|---|---|---|
| Final spelling of switch keys | Specs 04, 07 | CFG-041 |
| `RETRELLYSRAG_HOME` and the data-home order | Spec 02, STO-011 | Section 4, CFG-051, CFG-053 |
| The corpus layer is `corpus_settings`; which keys raise the epoch | Spec 02 open point 4; spec 07 section 5; STO-151 | CFG-035 to CFG-038, `Aq` column, CFG-254 |
| Keys no project file, per-call parameter or tool may set | MST-134; OPS-039; COR-091, COR-092 | CFG-201 to CFG-204, section 8 |
| Profiles and linked groups shown read-only; `config` does not write profiles | Spec 07 sections 10, 15 | CFG-155 |
| `config` writes need approval on every call | OPS-039 | CFG-253, CFG-204, CFG-205 |
| Parameters, error codes and keys of the `config` tool | Spec 10 section 12.8, section 20 | Section 9, CFG-121, CFG-260; spec 10's four keys in 5.5 and 5.1 |
| `preapproved_tools` refused by `config` with `CFG_KEY_NOT_WRITABLE`; one table of writers | MST-134; OPS-039 | CFG-203, section 8 |
| Spec 15's keys; security keys never written by `corpus_configure` or a project file; loose-permission rule | Spec 15 section 20; SEC-002; SEC-192 | Sections 5.3, 5.7, 8; CFG-115, CFG-202 |
| Corpus-settings write needs `write_settings`, read needs `see` | Spec 07 section 13 | CFG-206 |
| `RETRELLYSRAG_HOME`, `RETRELLYSRAG_TOOLSETS`, `RETRELLYSRAG_OFFLINE` | Specs 02, 10, 15 | Section 4 |
| SQLite settings with no key are not configurable | Spec 02 section 4 | Note under 5.1 |
| A credential value is never stored or shown | MOD-043; SEC-210, SEC-211 | CFG-032, CFG-123, CFG-152 |
| Keys written by the plugin | Spec 09 | Section 10 |
| Result cache keyed on settings (D-040) | Spec 05 QRY-180 | CFG-015; spec 05 includes the fingerprint |
| CLI `config` command: what it must do | Spec 11, PLG-270, PLG-313 | CFG-205, CFG-261 |
| Spec 11's keys, variables and the default-provider setting | Spec 11 section 5, PLG-053; MOD-002 | Sections 4, 5.1, 5.2 |
| Milestone of each requirement | Spec 16 section 11, RDM-101 | Section 13. Spec 16 changes its `CFG` rows to match |
| `status`, `doctor` and the hook show a held setting; `corpus.rename` records moved keys | Spec 13 (OPS section 7, `status`, `doctor`); spec 11 PLG-141 | CFG-119, CFG-304 |
| `config` block lists `derived`, `owner`, `reason`, `ignored`, `project_may_override`, `takes_effect`, `restrictive`, `held` and the code `CFG_SETTING_HELD` | Spec 10 | CFG-150, CFG-151, CFG-154, CFG-260 |

**Keys added by this file:** none. Error codes `CFG_FILE_INVALID`, `CFG_WRITE_BUSY`, `CFG_WRITE_FAILED`, `CFG_SETTING_HELD` and notice codes `CFG_KEY_IGNORED`, `CFG_ENV_INVALID` are added to those spec 10 names; spec 10 lists them in its `config` block.

## Open points

1. **Switch `conflicts.detection` is held outside `tiers.switches`.** Settled: spec 04 section 14 now says so, and CFG-041 and CFG-014 state the key and its tier-derived default.
2. **`models.embed.*` writer.** Settled: spec 07 section 5 now gives `model_assign` only the `models.assign.<role>` overrides. The `models.embed.*` tuning keys are user-level keys written by `config` and the CLI.
3. **`tiers.t1.convex_alpha` and the corpus layer.** Settled: spec 07 section 5 lists the key, written by spec 04's calibration, and says it raises the epoch.
4. **Thread keys.** Settled: `hardware.search_threads` governs vector search (spec 02) and `hardware.threads` and `hardware.background_threads` govern model inference (MOD-054).
5. **TOML writer dependency.** Part settled: `tomlkit` is MIT-licensed and pure Python (CFG-046). The M0 plan confirms the choice before the dependency is added.
6. **No generic environment override.** Settled as drafted: CFG-050 closes the variable list, so no process variable can set an approval, a budget or a security key. A general `RETRELLYSRAG_<KEY>` override would need a decision.
7. **`Aq` for keys outside spec 07's inventory.** Settled: the classification of section 5 stands, with the rule of CFG-015 that a key in doubt is `y`. The reviewer pass checks each owner's rows.
8. **Tier tuning keys at the corpus layer.** Settled: spec 04 section 14 and spec 07 section 5 let `corpus_configure` set the `tiers` tuning keys for one corpus, and section 5.4 lists them with layers `U C`. The keys of spec 01 that spec 07 does not list (`ingest.origin.*`, `ingest.locator.*`, `ingest.originals.warn_bytes`) stay user-level.
9. **No per-key ranges.** Owner specs rarely state a minimum and maximum. CFG-102 sets default ranges by kind of value, and each milestone's plan fills a key's bounds from the owner's requirement text. A value an owner needs outside the default range is a defect to report to that owner.
10. **`query.budget.*` against `budgets.query.*`.** Settled: spec 05 no longer has `query.budget.max_usd` or `query.budget.max_llm_calls`. The ceilings are spec 13's `budgets.query.max_usd` and `budgets.query.max_llm_calls` (QRY-040, OPS-061).
11. **`data.home` as CLI-only.** Settled: STO-011 says no tool call writes it, and the setup skill uses `retrellys setup --data-home` (PLG-051).
12. **Pre-approval and `config`.** Settled: MST-134 and OPS-087 now state that a pre-approval never covers a `config` write.
13. **Ordinary `config` writes at the CLI.** Settled: PLG-313 lists `config set` and `config unset` among the commands that confirm at a terminal.
14. **Master spec gaps.** Settled: master section 10 names the five layers and the process settings, and MST-123 names the settings fingerprint in the result-cache key (QRY section 12).
15. **Variables the Anthropic SDK reads.** Settled by D-063: the adapters pass the endpoint explicitly (MOD-046).
16. **Search while access rules cannot be read.** Settled by D-062: as drafted (CFG-119); a copy in `registry.db` is revisited if broken files prove common.
17. **A project file can loosen a corpus's `strict`.** Settled by D-069: the project value applies only when the corpus layer holds none (CFG-004).
