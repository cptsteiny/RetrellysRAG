# 07 - Corpora and subscriptions

| | |
|---|---|
| Status | in review |
| Last changed | 2026-11-16 |
| Implements decisions | D-015, D-016 (per-corpus setting), D-024, D-032, D-038 (project file and profiles), D-039 (per-corpus value), D-040 (corpus cards, access rules), D-041 |
| Requirement prefix | `COR` |
| Depends on | `00-master-spec.md`, `01-data-model-and-provenance.md`, `02-storage.md`, `03-ingestion.md`, `08-conflict-resolution.md`, `09-models-and-providers.md`, `14-evaluation-and-telemetry.md`; interfaces to 04, 05, 06, 10, 12, 13, 15 (section 17) |

## 1. Purpose

This file defines the life of a corpus (create, configure, rename, delete, register), the settings a corpus holds, the corpus card that describes it, and how an agent's set of corpora is worked out in four layers (D-024): session override, project file, named profile, user default. It also defines linked groups, the link advisor (D-032) and per-corpus access rules (D-040). Research basis: research 02, section 6; research 06, sections 1 and 2; research 05, section 5.3.

## 2. What lives where

| Thing | Store | Written by |
|---|---|---|
| Corpus identity, path, state, description, former ids, cloud permission | Registry `corpora` (section 4) | Lifecycle operations |
| Fixed identity facts (`corpus_uid`, `sizing_tokenizer`, `embed_assignment`) | `corpus_meta` in `corpus.db` | Creation; `model_assign` for the embedder |
| Corpus configuration layer | `corpus_settings` in `corpus.db` (travels with export and snapshots) | `corpus_configure` and the tools of section 5 |
| Named profiles; linked groups; link suggestions | Registry `profiles`; `linked_groups`, `linked_group_members`; `link_suggestions` | CLI and `config` tool; `link_groups` and the advisor |
| User default set, selected profile, advisor and card keys, access rules | User `config.toml` | CLI and `config` tool |
| Project file | `.retrellysrag.toml` in the project | A person (no tool writes it) |
| Session override | Process memory | `subscribe`, `unsubscribe` |
| Corpus card | `derived_artifacts`, kind `corpus_card` | The card job (section 6) |

| ID | Requirement |
|---|---|
| COR-001 | Subscription state exists only in the stores above. A corpus is referred to by `corpus_id` in the project file, profiles, the default set and access keys, and by `corpus_uid` in group membership. Only the registry holds a corpus's path. |
| COR-002 | The registry, the default set, profiles and groups hold no query text, no document text and no secret. |

## 3. Corpus lifecycle

### 3.1 Fixed at creation

| Fact | Where | Why it never changes |
|---|---|---|
| `corpus_uid` | `corpus_meta`, registry | Identity across rename, export and import (master section 5). |
| `sizing_tokenizer` (name and file hash) | `corpus_meta`; `ingest.chunk.tokenizer` | Chunk boundaries and `chunk_id`s depend on it (MST-127, ING-006). Changing it would re-chunk everything and orphan every derived artifact. |

| ID | Requirement |
|---|---|
| COR-003 | No tool, configuration write or import can change `corpus_uid` or `sizing_tokenizer` of an existing corpus. An attempt returns `COR_KEY_FIXED`. The only remedy is a new corpus. |

### 3.2 Create (`corpus_create`)

1. Validate `corpus_id` against master section 5 (`[a-z0-9][a-z0-9-]{0,47}`), the reserved words (COR-014), any existing `corpus_id`, and every `previous_ids_json` entry of any corpus (COR-031). Else `COR_ID_INVALID` or `COR_ID_EXISTS`.
2. Choose the location: `<data home>/corpora/<corpus_id>/` (`location_kind = home`), or the given `path` (`external`). Apply the path check (STO-013). An external directory must be empty or absent.
3. Assign a UUIDv7 `corpus_uid`. Fix `sizing_tokenizer` by spec 09's rule (MOD-075: the tokenizer of the profile's default embedder); an explicit `ingest.chunk.tokenizer` argument wins. When the call carries `size_hint_bytes`, ask spec 09 for the embedder assignment now (`pick_embedder`, MOD-070); otherwise the corpus has no embedder yet and the pick runs at its first ingestion, once the discover step has sized it.
4. Create the directory and database with `corpus_meta` (STO-017), then write `corpus_settings` rows that pin today's values of keys whose user-level default must not drift later: `tiers.tier = "T1"` (master section 6.1), `ingest.originals.store` and `ingest.history.searchable` (copied from the user keys, spec 01 section 14). The sizing tokenizer is not a settings row: it is `sizing_tokenizer` in `corpus_meta` (COR-003, CFG-037).
5. Insert the registry row (state `active`, `cloud_permission = unset`).
6. If `subscriptions.auto_subscribe_new` is true, append the corpus to the user default set and add it to this session's override.
7. Return the `corpus_info` of the new corpus. No ingestion is started; the caller uses `ingest` (spec 03).

**Register an existing directory** is `corpus_create` with `register_path`. It follows STO-015 and writes nothing into the directory. It refuses a duplicate `corpus_uid` (`STO_CORPUS_DUPLICATE_UID`). A `corpus_id` already taken is refused unless `as_id` gives a free one, which is written to the registry only (the directory keeps its internal `corpus_id`; the registry is authoritative, STO-016).

| ID | Requirement |
|---|---|
| COR-010 | Creation makes a corpus with a valid `corpus.db`, a registry row, tier T1 and, when a size hint was given, an `embed_assignment` (or none, with a notice, when spec 09 returns none), in that order, and a crash between steps leaves at most an `unregistered` directory (STO-017), never a row without a database. |
| COR-011 | A new corpus has no sources and no card. It is searchable at once and returns the empty result (MST-001 holds after the first `ingest`). |
| COR-012 | A registered corpus gets `cloud_permission = unset`, never a value from elsewhere (COR-064). |
| COR-013 | `corpus_create` needs no approval. It creates nothing outside the data home except at an explicit `path`. |
| COR-014 | The words `all`, `default` and `none` are reserved, because tools, the CLI and the configuration use them as values (`unsubscribe` takes `all`). They are refused with `COR_ID_INVALID` as a `corpus_id`, an `as_id` and a `rename_to`. They fit the slug form of master section 5, so only this file stops them. |

### 3.3 Rename

Rename is `corpus_configure` with `rename_to`.

| ID | Requirement |
|---|---|
| COR-030 | A rename changes the registry `corpus_id` and nothing in the corpus directory (STO-016) and nothing in the query log, which keys history on `corpus_uid` (STO-270; spec 14 section 2.1 records the `corpus_id` at query time for display only). In one registry transaction it also rewrites the `corpus` field of every profile entry and every id in a profile's `exclude` list. After commit it rewrites the user default set and the `access.corpora.<id>` and `budgets.corpora.<id>` keys in `config.toml`. The rewrite of `access.corpora.<id>` and `budgets.corpora.<id>` keys moves only the `<corpus_id>` segment (CFG-304). |
| COR-031 | The old id is appended to `previous_ids_json` and stays resolvable as an alias: a subscription entry, project file or `kb://` address naming the old id resolves to the corpus with notice `COR_ALIAS_USED`. A current `corpus_id` always wins over an alias. A new corpus cannot take an id that is an alias (`COR_ID_EXISTS`); a user may release aliases with `corpus_configure` `forget_aliases`. |
| COR-032 | If the config rewrite fails after the registry commit, the old keys still resolve through the alias and `doctor` reports the stale keys. A move of the stale keys by `doctor` changes only the `<corpus_id>` segment and is confirmed by a person (CFG-304). |

### 3.4 Delete, unregister, missing path

| ID | Requirement |
|---|---|
| COR-040 | `corpus_delete` needs approval on every call (master section 11). The approval summary shows: `corpus_id`, location kind, size (STO-301), sources and versions, number of profiles, groups and subscriptions that name it, snapshots (spec 13), and the `mode`. Deletion removes the corpus's snapshots and takes none first (OPS-165), and the summary says so. |
| COR-041 | `mode = delete` (default) follows STO-017: set state `deleting`, cancel the corpus's jobs, wait up to 30 s `[CAL]` for the worker lease to be released (else `COR_CORPUS_BUSY`, retryable, and the state stays `deleting`), remove the directory, delete the row. `mode = unregister` is allowed only for `external` corpora: it deletes the row and leaves every file. It also cancels the jobs that wait on the corpus's pending approvals, whose requests become `failed` (OPS-086, OPS-089). |
| COR-042 | Before the directory is removed `corpus_delete` calls spec 13's `before_delete(corpus)`, which owns snapshots, the audit entry and any data on disk beyond the registry row and directory. After the row is deleted it removes the corpus from every profile (its entries and its `exclude` list) and the default set, removes its `access.corpora` and `budgets.corpora` keys, deletes its `link_suggestions` rows, removes it from its linked group (a group left with fewer than two members is dissolved), and calls the query-log purge for the corpus's `corpus_uid` (EVL-013: a query that searched only this corpus is deleted; for a query that searched others, only this corpus's result, conflict and shadow rows go). Each removal is written to the audit entry. `corpus_delete` passes the removal counts (profile, group and default-set entries, query-log rows) to the `corpus.delete` entry (OPS-260). |
| COR-043 | A corpus in state `deleting` is invisible to the resolver, `corpus_list` (except with `include_states`) and every query. Calling `corpus_delete` again resumes the deletion. A project file cannot be edited by the plugin; a project file that still names the corpus gets `COR_PROJECT_CORPUS_MISSING`. |
| COR-044 | A corpus whose registered path is gone has state `missing` (STO-016). It is listed with that state, skipped by the resolver with notice `COR_CORPUS_MISSING` naming the corpus (not the path), and never removed automatically. The user's options are `corpus_configure` `relocate_to` (re-registers the path under STO-015 checks, requires the same `corpus_uid`) or `corpus_delete` with `mode = unregister`. |

## 4. Registry content

Spec 02 section 3 defines the keys. This section defines the rest.

**`corpora`** adds these columns by migration:

| Column | Type | Meaning |
|---|---|---|
| `description` | text, null | User text, at most 500 characters `[CAL]`. |
| `previous_ids_json` | text | JSON list of former `corpus_id`s, oldest first. |
| `cloud_permission` | enum | `unset` (default), `allow`, `local_only` (master section 8.4; D-039). Machine-local: the registry is neither exported nor snapshotted. |
| `cloud_decided_at` | timestamp, null | When the user decided. |
| `updated_at` | timestamp | Last lifecycle change. |

**`profiles.body_json`**: `{"description": text, "inherit": bool, "entries": [Entry], "exclude": [corpus_id]}`. An `Entry` is `{"corpus": corpus_id, "retrieval_weight": number, "trust_tier": text}`. Defaults for missing fields are in section 10.

**`linked_groups.body_json`**: `{"description": text, "created_via": "advisor"|"manual", "approved_at": timestamp, "excluded_names": [normalized name], "preview_summary": object|null}`. **`linked_group_members`** holds (`group_id`, `corpus_uid`) plus `added_at`; its `body_json` is empty. `linked_groups.name` follows the `corpus_id` slug form.

**`link_suggestions`** (new registry table, section 12.6): key `pair_key` (the two `corpus_uid`s, sorted, joined by `:`); `state` (`candidate`, `open`, `applied`, `dismissed`); `created_at`, `updated_at`, `last_scanned_at`, `dismissed_at`; `body_json` (the advisor findings, section 12).

| ID | Requirement |
|---|---|
| COR-050 | A corpus belongs to at most one linked group. The repository enforces this inside the transaction that adds a member, because spec 02's member index is not unique. A group has two or more members. |
| COR-051 | Registry writes of this file are short `BEGIN IMMEDIATE` transactions (STO-030). A read-only registry leaves queries working: the resolver uses the last read and the writes fail with `STO_REGISTRY_READONLY` (STO-034). |

## 5. Per-corpus settings

The corpus layer is the `corpus_settings` table (`key`, `value_json`, `updated_at`), confirmed here as spec 02 open point 4 asks. Effective value of a key: the corpus row if present, else the user config, else the built-in default (master section 10). The project file supplies no corpus key except `conflicts.resolution`, and one non-corpus key, `query.depth` (COR-091, COR-092); where `conflicts.resolution` sits in the order of layers is spec 12's (CFG-004). "Affects queries" is true when a write changes what a search returns; such a write raises the index epoch in the same transaction (STO-151, MST-123).

| Key group | Meaning owned by | Default | Affects queries | Written by | Cost of a change |
|---|---|---|---|---|---|
| `tiers.tier` | 04, 06 | `T1` | yes | `tier_set`, and the escalation engine (ESC-003, actor `system:escalation`) | Per spec 06 (consent when costly) |
| `tiers.switches."<name>"` (names of master 6.2; spelling of spec 04, section 14) | 04 | per tier preset | yes | `tier_set`, and the escalation engine (ESC-003) | Per spec 04 index builds |
| `tiers.pin` | 06 | none | no | `tier_pin`, and `tier_set` with `repin` (ESC-180) | None |
| `tiers.t0.*` to `tiers.t5.*`, `tiers.lazy.*`, `tiers.cache.*` (the tuning keys of spec 04, section 14) | 04 | the user-level value | yes, except the build, scheduling and cache keys spec 12 marks `n` | `corpus_configure` | A key that changes what an index holds marks that asset stale (MST-121); spec 04 lists the keys (TIR-154) |
| `tiers.t1.convex_alpha` | 04 | written by calibration | yes | Spec 04's `fusion_calibrate` (TIR-072) | None |
| `escalation.mode` and other `escalation.*` | 06 | `auto` | no | `corpus_configure` | None |
| `ingest.sources` | 03 | empty | no | `ingest`, `corpus_configure` | None until a sync (which raises the epoch) |
| `ingest.*` toggles, limits, ignore, tags, scope, parser, chunk size (not the tokenizer, and not the security keys of the next row) | 03 | spec 03 section 20 | no | `corpus_configure` | Marks versions `stale_processing` (ING-045); reprocessing on request |
| `ingest.secrets.*`, `ingest.injection.*`, `ingest.limits.max_archive_*` (security settings; spec 15 section 20, and `ingest.secrets.mode` of spec 03) | 15, 03 | spec 15 section 20; `ingest.secrets.mode` is `mask` | no | `config` tool (approval on each write), CLI; never `corpus_configure` (SEC-002) | Marks versions `stale_processing` (SEC-045, SEC-064); reprocessing on request |
| `ingest.watch.*`, `ingest.schedule.*`, `ingest.refresh.*` | 03 | off | no | `corpus_configure` | None |
| `ingest.originals.store` (`store_originals`) | 01 | true | no | `corpus_configure` | None now; DAT-052, DAT-053 say what later syncs do |
| `ingest.history.searchable` (`history_searchable`) | 01 | false | yes | `corpus_configure` | Effect on stored versions is spec 01's (DAT-074) |
| `ingest.history.retention_*` | 01 | 3, 365 | no | `corpus_configure` | Expiry at next sweep (DAT-076) |
| `models.embed` assignment (in `corpus_meta`) | 09 | adaptive pick | yes | `model_assign` | New index beside the old (MOD-152) |
| `models.assign.<role>` overrides (the `models.embed.*` tuning keys are user-level only, spec 12) | 09 | user level | yes for `rerank`, `nli`, `classify`, `ner`; no for LLM roles (MOD-151) | `model_assign` | Per spec 09 |
| `conflicts.*` (detection, resolution, authority classes and rules, scope, dates, policies) | 08 | spec 08 section 14 | yes, except `conflicts.verdict_cache` and `conflicts.ruling_quote_chars` (spec 12 marks them `n`) | `corpus_configure` | Authority change reclassifies, no re-parse (CFL-113) |
| `privacy.cloud_permission` (registry column) | 15 | `unset` | no | Spec 15's flow; `corpus_configure` may only set `local_only` or `unset` | None; applies at the next LLM step |
| `evaluation.shadow.*`, `evaluation.golden.*` | 14 | spec 14 section 14 | no | `corpus_configure` | None |
| `access.corpora.<id>.*` (user config) | 07 | no rules | yes (visibility) | `config` tool, CLI | None |

| ID | Requirement |
|---|---|
| COR-060 | `corpus_configure` accepts only keys of the inventory whose "Written by" names it. A key owned by another tool returns `COR_KEY_ELSEWHERE` naming that tool: this stops an agent bypassing a tool's approval or consent. An unknown key returns `COR_KEY_UNKNOWN`; a value the owner's validator rejects returns `COR_VALUE_INVALID` with the owner's message. |
| COR-061 | One `corpus_configure` call validates every key first and then writes all of them in one `corpus.db` transaction. Either all apply or none. If any written key is flagged "affects queries" the same transaction raises the epoch with reason `settings:<first key>`. |
| COR-062 | `corpus_settings` writes are short single transactions that any server process may make, like job enqueue (STO-053). The escalation engine uses the same settings write and may add its `eval_records` row in the same transaction (ESC-003). |
| COR-063 | Keys that start spend or a standing consent (`conflicts.detection = llm`, `conflicts.adjudication = true`, `evaluation.shadow.allow_paid`) are refused by `corpus_configure` with `COR_CONSENT_REQUIRED` unless the owning spec's consent flow (CFL-043, EVL-170) is completed in the same call through elicitation. On a host without elicitation they are set only through the `config` tool or CLI. The consent is a `request_consent` call with `origin = configure` and `mode = one_off`, using steps 2 and 6 only (OPS-043). |
| COR-064 | `cloud_permission` is never read from a bundle. Per operation: import that creates a corpus sets `unset`; registration of an existing directory sets `unset`; `rediscover_corpora` (STO-033) sets `unset`; a snapshot restore and an import with `on_exists = replace` leave the stored value as it was (the registry is not in the bundle or snapshot, OPS-133, OPS-163). A set to `unset` by one of these writes `cloud_decided_at` null and `decided_by = system`. Spec 15 owns the prompt and the decision to set `allow`; this file stores the value, returns it through `get_cloud_permission(corpus)` and writes it through `set_cloud_permission(corpus, value, decided_by)`, which sets `cloud_decided_at` and writes the audit event in the same registry transaction (SEC-174). `decided_by` is one of `prompt` (an elicitation answer, SEC-175), `approval` (`retrellys approve`), `cli` (`retrellys privacy set`), `configure` (`corpus_configure`, which may set only `local_only` or `unset`) and `system` (the resets above); it is held in the audit event only, not in the registry. Only the `prompt`, `approval` and `cli` callers may pass `allow` (SEC-175). |
| COR-065 | Every `corpus_configure` call that changes a value writes one audit event (spec 13) with the corpus, the keys, and old and new values each cut to 200 characters `[CAL]`. |
| COR-066 | `corpus_configure` adds or removes an authority rule as `add_authority_rule` and `remove_authority_rule`, each a rule of CFL-111. A `source` rule (an exact source address) is how one source is tagged by hand (CFL-111, CFL-112 `manual`). The call validates the address against the corpus, appends or removes the rule in `conflicts.authority_rules`, and triggers the reclassification pass (CFL-113). No separate tagging tool exists. |
| COR-067 | `corpus_configure` also takes `description`, `rename_to`, `relocate_to`, `forget_aliases` and `refresh_card`. Settings keys and these actions may be combined in one call; rename is applied last. |

## 6. Corpus cards (D-040)

A card helps an agent or person choose corpora. It has a **stored part** (computed from content, refreshed on triggers) and a **live part** (read at query time, never stored).

| Part | Field | How it is computed (no LLM) |
|---|---|---|
| Stored | `types` | SQL counts of current sources by format group, by `authority_class` where any is set, and by language (share). |
| Stored | `date_range` | Earliest and latest effective document date of current sources, using spec 08's date selection (CFL-102) and counting only confident dates; plus `dated_share` (sources with one). Null when none. |
| Stored | `topics` | Up to `subscriptions.cards.topics` (12 `[CAL]`) distinctive terms or two-word phrases. Sample `subscriptions.cards.sample_chunks` (2,000 `[CAL]`) indexed chunks evenly by `chunk_seq`; score each term `tf_total * ln(N / df)` over the sample; keep terms with `df >= 3` and `df <= 20%` of the sample `[CAL]`, after a language stoplist; merge adjacent terms that occur together in at least half (50% `[CAL]`) of their chunks. |
| Stored | `top_entities` | Up to 10 `[CAL]` entity names by mention count, only when the T4 entity graph exists. |
| Stored | `sample_headings` | Up to `subscriptions.cards.headings` (20 `[CAL]`) heading paths cut to two levels, ranked by the number of distinct sources they occur in, then chunk count, after a short stoplist (contents, introduction, overview, index, references). |
| Stored | `sample_titles` | Up to 10 `[CAL]` source titles with the most chunks. |
| Stored | `summary` | Absent unless `subscriptions.cards.llm_summary` is true (COR-087). |
| Live | `size` | Sources, versions, chunks, tokens (sum of `token_count`), via `corpus_counts` (STO-302). |
| Live | `tier` | Tier label, `(custom)` if switches differ (MST-072). |
| Live | `coverage` | Chunks with and without vectors (STO-105, ING-253); graph state at T4 and above. |

| ID | Requirement |
|---|---|
| COR-080 | The stored part is a derived artifact of kind `corpus_card`, generator kind `algorithm` with the code version, `text` the canonical JSON of the stored fields. It has `support` links to the chunks whose headings it shows (at most 20 `[CAL]`), which satisfies DAT-140. A refresh creates a new artifact and tombstones the old (DAT-165). |
| COR-081 | A card is never indexed, embedded or returned by `search`. It is returned only by `corpus_list` and `corpus_info`. Writing a card does not raise the index epoch. |
| COR-082 | Building a card makes no LLM call, reads at most `subscriptions.cards.sample_chunks` chunk texts, and stops after `subscriptions.cards.max_seconds` (20 `[CAL]`), keeping the fields finished so far and marking the card `partial`. Cost class `free`. |
| COR-083 | **Refresh triggers.** The lease holder enqueues a card job (a) after the first run that commits a document to a corpus with no card; (b) at the end of a run after which added, changed and removed sources since the card was built are at least `subscriptions.cards.refresh_fraction` (0.10 `[CAL]`) of current sources or `subscriptions.cards.refresh_min_changed` (500 `[CAL]`); (c) when the card is `stale` through propagation (spec 01 section 9, free so always automatic); (d) on `corpus_configure` `refresh_card`. No refresh runs within `subscriptions.cards.min_interval_minutes` (60 `[CAL]`) of the last one, except (d). |
| COR-084 | The live part is computed on each `corpus_info`, so size, tier and coverage are never out of date. `corpus_list` returns a brief card: size and tier (live), and, when a stored card exists, the first 5 `[CAL]` topics and `date_range`, cut to `subscriptions.cards.brief_chars` (400 `[CAL]`). Before a stored card exists (every corpus until M2, and a corpus not yet carded) the brief card holds the live fields only and `card_reason = "not_built"`. |
| COR-085 | Titles, headings and topics come from documents. They are returned inside the untrusted-content envelope (MST-086) and are built from masked text (MST-124). |
| COR-086 | An empty corpus has `card: null` with `card_reason = "empty"`. A card whose artifact is `stale` is returned with `card_status = "stale"` until its refresh finishes. |
| COR-087 | The optional summary is one paragraph written by the `summarize` role from the stored fields only (no chunk text beyond headings and titles). It is cost class `paid`: it shows an estimate and needs consent, honours the corpus's cloud permission (D-039), and is stored in the same artifact with a generator record of kind `llm`. |

## 7. How the server learns its context

A **server context** is built when the process starts and updated when the host tells it more.

| Item | Sources, first match wins |
|---|---|
| Project directories | (1) `--project-dir`; (2) `RETRELLYSRAG_PROJECT_DIR`; (3) `CLAUDE_PROJECT_DIR`, exported by Claude Code to plugin MCP servers (research 06, section 1); (4) the roots from MCP `roots/list`, requested after initialize when the host declares the capability, and refreshed on `roots/list_changed` (research 06, section 2); (5) the process working directory; (6) none. Sources 1 to 3 give one directory; source 4 gives a list; source 5 is used only when it is neither the home directory nor a filesystem root. |
| Profile | (1) `--profile`; (2) `RETRELLYSRAG_PROFILE`; (3) `subscriptions.profile` in user config; (4) none. |
| Agent identity | `agent.name` and `agent.version` from `clientInfo` in the MCP initialize handshake; `agent.session`, the `session_id` of master section 5, created when the process starts; `agent.label` from `evaluation.log.agent_label` (EVL-002). From the CLI `agent.name = cli`. `agent.task` is per call, not context (COR-100). |

| ID | Requirement |
|---|---|
| COR-100 | The server builds one `ServerContext` holding `project_dirs`, `profile`, and `agent` (`name`, `version`, `session`, `label`). `agent.task` is not part of the context: it is the optional `task` parameter of one `search` call (at most 100 `[CAL]` characters, API-071), which spec 05 passes to spec 14 with that query; it is null when the call gives none. Spec 14 reads `agent` for every query record (EVL-002); this spec adds no other field to the log. |
| COR-101 | When the host sends no `clientInfo`, `agent.name` is `unknown` and `agent.version` is null. When it sends no roots and sets no variable, the working directory rule applies; when that gives none, there is no project file layer. None of these is an error (MST-102). |
| COR-102 | A host that does not support `roots/list` is not asked. A `roots/list` failure or timeout of 2 s `[CAL]` is treated as no roots. |
| COR-103 | Agent identity is self-reported and is used only for attribution. It never grants or denies access. Access rules use the profile (section 13). |
| COR-104 | `ServerContext` is read-only after the handshake except for roots refresh. It holds no operating-system user name, machine name or path in any value that spec 14 logs (EVL-017). |
| COR-105 | A profile named by the host configuration that does not exist in the registry is not an error: the layer is skipped and the first resolution of the session carries notice `COR_PROFILE_NOT_FOUND`. |

## 8. Subscription resolution (D-024)

### 8.1 Layers and entries

A **subscription entry** is `{corpus, retrieval_weight, trust_tier}` (section 11). Layers, highest priority first:

| Layer | Name in output | Source | Lifetime |
|---|---|---|---|
| 1 | `session` | Operations by `subscribe` and `unsubscribe` | The server process |
| 2 | `project` | `.retrellysrag.toml` (section 9) | While the file exists |
| 3 | `profile` | The profile of the context (section 10) | Until edited |
| 4 | `default` | `subscriptions.default` in user config | Until edited |

### 8.2 Algorithm `resolve_subscriptions(context)`

1. Collect the **base layers** that exist, in order: project, profile, default. A layer exists when it was found and valid. The default layer always exists (it may be empty).
2. Start with the highest existing base layer. Add its entries. While the layer just added has `inherit = true`, add the next lower existing layer's entries for corpora not already present. A higher layer's entry wins as a whole: weight and tier are never merged field by field.
3. Apply `exclude`: the `exclude` list of a layer removes the named corpora from the entries it inherits from the layers below it, and the lists of every layer already in the inheritance chain accumulate (a name excluded by the project layer is also dropped from the default layer when the profile layer inherits it). An `exclude` never removes an entry of its own layer, and the `exclude` of a layer with `inherit = false` removes nothing. Names are compared after alias resolution (COR-031): an id in an `exclude` list, or in an entry, is first resolved to a corpus; a name that resolves to no corpus matches nothing.
4. Apply the session operations in the order made: `add` replaces or inserts the entry; `drop` removes the corpus; `revert` removes the session operation for that corpus.
5. For each remaining entry resolve the id (current id, then alias), then check state and access. Skip, with a reason, an entry whose corpus is not found, hidden from the profile (section 13), `missing`, or `deleting`.
6. Apply the project-file and session trust cap (COR-122).
7. Compute the group views (section 12.1) for the entries that remain, and the `fingerprint`.
8. Return `ResolvedSubscriptions`.

```
ResolvedSubscriptions
  entries:  [ {corpus_id, corpus_uid, retrieval_weight, trust_tier, layer, read_only} ]
  profile:  name or null
  project_file: { status: absent|ok|invalid|disabled, root_index, ignored_keys: [..] }
  skipped:  [ {corpus, layer, reason: unavailable|missing_path|deleting} ]
  groups:   [ {group_id, name, members_present: [corpus_uid], excluded_names: [..]} ]
  fingerprint: first 16 hex of SHA-256 over canonical JSON of entries (uid, weight, tier),
               and of each group (id, member uids, excluded names, updated_at)
  notices:  [ Notice ]
```

| ID | Requirement |
|---|---|
| COR-110 | Resolution follows 8.2 exactly. A test builds all four layers with overlapping corpora, `inherit` true and false, an `exclude`, and session `add`, `drop` and `revert`, and checks the entries and their `layer`. The `exclude` cases: the top layer's own `exclude` removes the named corpus from a lower layer's entries (the section 9 example) and not from its own entries; an `exclude` on a layer with `inherit = false` removes nothing; the excludes of two layers in a chain accumulate; an `exclude` naming a former id (alias) removes the corpus. |
| COR-111 | The default value of `inherit` is false in the project file and in a profile. With nothing selected and an empty default set the result has no entries, and `search` returns `QRY_NO_SUBSCRIPTIONS` (MST-101). |
| COR-112 | `reason` shows the agent `unavailable` for both a corpus that does not exist and one hidden by access rules, so a hidden corpus's existence is not revealed (COR-300). The CLI shows the true reason. |
| COR-113 | Each skipped entry produces notice `COR_SUBSCRIPTION_SKIPPED` once per session per corpus (MST-083), with `corpus` set. Resolution never fails because one entry is bad. |
| COR-114 | Spec 05 calls `resolve_subscriptions` once per query and includes `fingerprint` in its result-cache key beside each corpus's index epoch, so a weight, tier or group change cannot return a cached package. |
| COR-115 | The resolver caches the registry reads keyed on `PRAGMA data_version` of `registry.db`, the `config.toml` stat, and the project file's size and `mtime_ns`. A warm resolution makes no registry query and takes under 5 ms `[CAL]`. A change to any of the three shows at the next query. |
| COR-116 | Spec 08 reads a corpus's trust tier through `trust_of(corpus_uid)` on the same result (CFL-118). The tier of every evidence item's corpus is therefore known to conflict resolution. A corpus not in the result has no tier and is never queried. |
| COR-117 | `subscription_list` returns `ResolvedSubscriptions` with the layers consulted and, for each entry, the requested weight (spec 05 adds the weight applied after its clamp at query time). |

## 9. The project file

Location: the file `.retrellysrag.toml` in the project root. The server looks in each project directory (section 7), then in each parent up to and including the first directory that contains `.git`, at most `subscriptions.project_file.max_depth` (10 `[CAL]`) levels, never in the home directory or above it. The first file found for the first project directory that has one is used.

```toml
# .retrellysrag.toml  (safe to commit; holds no secrets)
version = 1
inherit = true                  # true: also include the profile and default sets below this file
exclude = ["scratch"]           # removes these corpora from the entries inherited from lower layers

[[subscribe]]
corpus = "project-specs"
retrieval_weight = 1.2          # number from 0.1 to 10 (COR-120); spec 05 clamps it
trust_tier = "high"             # high | normal | low

[[subscribe]]
corpus = "team-notes"
trust_tier = "low"

[query]
depth = "auto"                  # fast | auto (deep is not allowed here)

[conflicts]
resolution = "auto"             # auto | show_all | strict

[setup.project-specs]           # hint for a machine that lacks this corpus
description = "Specifications for this project"
roots = [{ kind = "folder", path = "docs", include = ["**/*.md"] }]   # relative to the project root
```

| Key | Allowed values | Meaning |
|---|---|---|
| `version` | `1` | Format version. A higher value is read as far as known; the keys it adds are ignored with notice `COR_PROJECT_KEY_IGNORED` (COR-091). |
| `inherit`, `exclude` | bool; list of `corpus_id` | Section 8.2. |
| `[[subscribe]]` | `corpus` (required), `retrieval_weight`, `trust_tier` | One entry. |
| `[query] depth` | `fast`, `auto` | Default depth for this project. |
| `[conflicts] resolution` | `auto`, `show_all`, `strict` | Default resolution for this project. |
| `[setup.<corpus_id>]` | `description`, `roots` | Hint shown when the corpus is missing (COR-094). |

| ID | Requirement |
|---|---|
| COR-090 | The project file is read with the standard-library TOML parser, never executed, at most `subscriptions.project_file.max_bytes` (65,536 `[CAL]`) long. A file over the limit, or unparseable, or with `version` missing, is `invalid`: the layer is skipped as if absent and notice `COR_PROJECT_FILE_INVALID` is returned once per session. |
| COR-091 | The set of keys in the table above is a whitelist. **A key the file may not hold** (any other key) is ignored and named in `ignored_keys` and notice `COR_PROJECT_KEY_IGNORED`. **A whitelisted key with a bad value** (for example `depth = "deep"`, `retrieval_weight = 0`, an unknown `trust_tier`) is ignored the same way except that the notice is `CFG_KEY_IGNORED`, layer `project`, reason `invalid_value` (CFG-110, CFG-114); the key counts as absent, so the layer below supplies the value, and for a `[[subscribe]]` field the default of section 11 applies (COR-123). A `[[subscribe]]` entry with no `corpus`, or a `corpus` that is not a valid id, is dropped with the same notice. Keys in the roots `data`, `hardware`, `providers`, `models`, `privacy`, `access`, `budgets`, `tiers`, `escalation`, `ingest`, `evaluation`, and any key that concerns approval, credentials or tokens, are never read from a project file. |
| COR-092 | A project file cannot switch off or weaken approval for any tool (MST-134), set a provider, credential, path or model, change an access rule or cloud permission, set a corpus key (the one exception is `conflicts.resolution`; `query.depth`, the only other settings key, is not a corpus key), or enable spend: `deep`, `answer` mode and every key that starts a paid step are outside the whitelist. |
| COR-093 | The file holds no secret. When spec 15's secret scan finds one in the file text, the server returns notice `COR_PROJECT_SECRET_SUSPECTED` and `doctor` reports it; the whitelist still applies. The plugin never writes to the file, including from `subscribe`. |
| COR-094 | An entry naming a corpus this machine does not have (or one the profile cannot see) is skipped. The notice `COR_PROJECT_CORPUS_MISSING` names the corpus and, if `[setup.<id>]` exists, gives its `description` and roots with the hint to call `corpus_create` then `ingest`. The server creates nothing by itself. A `roots` path that is absolute or leaves the project root through `..` is dropped from the hint. |
| COR-095 | `corpus_create` accepts `setup_from_project`: it reads `[setup.<id>]` from the project file found for the context and applies the description only; roots are passed to `ingest` as a separate, visible call. |
| COR-096 | A `trust_tier = high` in the project file is treated as `normal` unless `subscriptions.allow_high_trust_overrides` is true (COR-122). |
| COR-097 | The file is re-read when its size or `mtime_ns` changes. A deleted file removes the layer at the next query. |
| COR-098 | With `subscriptions.project_file.enabled = false` no project file is looked for or read: `project_file.status` is `disabled`, there is no project layer and no notice is raised. |

## 10. Named profiles and session overrides

**Profile.** A named, user-defined set of entries for a role (for example a reviewer agent). It is defined in the registry (`profiles`) with the CLI `retrellys profile` commands (spec 11). No tool writes a profile: `subscribe` is session-only, and the `config` tool shows profiles read-only (section 15). A profile is selected by the agent's configuration (section 7): the server argument or environment variable that the agent's MCP configuration sets, or the user's `subscriptions.profile` as a fallback. A project file does not select a profile.

| ID | Requirement |
|---|---|
| COR-140 | A profile name is a slug (`[a-z0-9][a-z0-9-]{0,31}`). Its entries follow the rules of an entry: `corpus` is a `corpus_id`; a missing weight is 1.0 and a missing tier `normal`. A profile may name a corpus that does not yet exist; it is skipped until it does. |
| COR-141 | Deleting a corpus removes it from every profile (COR-042). Deleting a profile does not touch any corpus. |
| COR-142 | A **session override** is an ordered list of operations held in server memory: `add` (from `subscribe`), `drop` (from `unsubscribe`), and removal of one (from `unsubscribe` with `revert`). It lasts until the server process exits. It is never written to disk, never shared with another process, and does not survive a restart of the server, including one in the middle of a host session. |
| COR-143 | `subscribe` never writes a profile, the default set or any file. To keep a change, the user edits the profile with the CLI, or the default set (`subscriptions.default`) with the CLI or the `config` tool. The `subscribe` result says the change is for this session only. |
| COR-144 | `corpus_create` adds the new corpus to this session's override in addition to the default set (COR-010 step 6), so the creating agent can query it at once. |

## 11. Retrieval weight and trust tier (D-015)

The two values are separate and set separately. Neither is derived from the other (research 02, section 6.3). A subscription holds both.

| Value | Name | Type and accepted input | Default | Used by | Where it lives |
|---|---|---|---|---|---|
| Retrieval weight | `retrieval_weight` | finite number from 0.1 to 10 `[CAL]` | 1.0 `[LIT]` (research 02, section 6.3: ship with 1.0) | Spec 05: ranking bias, clamp and the guaranteed per-corpus minimum share | Every layer's entry |
| Trust tier | `trust_tier` | `high`, `normal`, `low` (master section 8.4) | `normal` | Spec 08 only: authority policy, recency guard, tie-breaker (CFL-116) | Every layer's entry |

| ID | Requirement |
|---|---|
| COR-120 | A weight that is not a finite number from 0.1 to 10 returns `COR_WEIGHT_INVALID`; a tier that is not `high`, `normal` or `low` returns `COR_VALUE_INVALID`. Both apply to `subscribe`. A bad value read from a stored layer (project file, profile, default set) is not applied: the field takes the default of this section (COR-123), the entry stays, and the resolver adds notice `CFG_KEY_IGNORED`, reason `invalid_value`, with layer `project`, `profile` or `user` (the default set) and never the value. A stored value is never changed by spec 05's clamp; the expanded evidence package reports both requested and applied weight (spec 05). |
| COR-121 | This file does not define how weight enters ranking, the clamp or the minimum share (spec 05), or how a trust tier is used (spec 08, CFL-115 to CFL-118). No code of this file reads either value except to store, validate and return it. |
| COR-122 | The **session** and **project** layers can be written by an agent or by repository content, so they cannot raise trust: `trust_tier = high` from either is `normal`, with notice `COR_TRUST_CAPPED` once per session (project file) or error `COR_TRUST_NOT_ALLOWED` (`subscribe`), unless `subscriptions.allow_high_trust_overrides` is true (default false). Lowering trust is always allowed. Profile and default layers are user-authored and may hold any tier (research 02, section 6.3, pitfall B5, security). The cap only lowers a tier from `high` to `normal`; it never removes a corpus or a claim (CFL-117). |
| COR-123 | An entry with a missing field takes the default of this section, not the value from a lower layer. |

## 12. Linked groups and the link advisor (D-032)

A **linked group** is a set of two or more corpora the user has declared to share an entity namespace. Inside a group, entities found in one corpus seed the graph walk in the others (spec 05 performs the walk; spec 04 owns entities). Graphs stay per corpus. Linking changes only which seeds are used, never what a corpus stores.

### 12.1 The group and its interface

| ID | Requirement |
|---|---|
| COR-200 | **Unlinked corpora are never bridged.** `bridge_allowed(corpus_uid_a, corpus_uid_b)` is true only when both belong to one group and both appear in the resolved subscription set of the query. Spec 05 and spec 04 call it before any cross-corpus seed is used. No other path creates a bridge, not shared names, not a common embedder, not a linked profile. |
| COR-201 | `groups_for(resolved)` returns, per group, the members present in the resolved set and the group's `excluded_names`. A group with fewer than two members present has no effect on that query. |
| COR-202 | `shared_terms(group_id, member_uids)` returns the normalized entity names that appear in at least two of the given members, minus `excluded_names`. It reads entity names through spec 04's `entity_names(corpus, limit)` and is cached on the tuple of the members' index epochs. Spec 08 uses it so that shared entity names count as shared terms in candidate-pair selection (CFL, section 4.2). A member with no entity graph contributes none. |
| COR-203 | `excluded_names` are names the user has marked as different things in different corpora. They never seed across corpora and never count as shared terms. |
| COR-204 | Group changes raise no corpus epoch. They change the resolver `fingerprint` (COR-114), which spec 05 keys its cache on. |

### 12.2 When and how the user is alerted

| Channel | What |
|---|---|
| Query result | Notice `COR_LINK_SUGGESTED` (`corpus` set to one of the pair) in the `search` package, once per session per pair and at most `subscriptions.link_advisor.max_alerts_per_session` (2 `[CAL]`) per session, when an `open` suggestion names two corpora that are both in the resolved set and not linked. The message gives the reason (overlap, demand or both) and the call to make. |
| `corpus_info` | The `link_suggestions` list for the corpus. |
| `status` and session-start hook | The number of open suggestions (spec 13 and spec 11 read `link_suggestion_count(context)`, COR-205). |

| ID | Requirement |
|---|---|
| COR-205 | `link_suggestion_count(context)` returns the number of suggestions in state `open` whose two corpora the context can see (COR-241), in one registry read, with no scan and no write. It is 0 when `subscriptions.link_advisor.enabled` is false. |

### 12.3 The scan that produces suggestions

| ID | Requirement |
|---|---|
| COR-210 | The resolver records every pair of unlinked corpora seen together in a resolved set, plus every pair co-subscribed in a profile or the default set, as a `candidate` row in `link_suggestions` when no row exists (a no-wait write that is skipped when the registry is busy). |
| COR-211 | A `link_scan` job (cost class `free`) is queued on the corpus with the lower `corpus_uid` of a `candidate` or `open` pair, reading the other corpus read-only. It is queued when the pair has never been scanned; or `subscriptions.link_advisor.scan_interval_days` (7 `[CAL]`) have passed and either corpus has gained or lost at least 10% `[CAL]` of its chunks since; and only if both corpora have at least `subscriptions.link_advisor.min_chunks` (200 `[CAL]`) chunks and `subscriptions.link_advisor.enabled` is true. |
| COR-212 | A scan runs helpers 1 to 3 below, stores the findings in `body_json`, sets `open` when helper 1 passes its bar (or helper 3 does), and writes nothing else. A `dismissed` pair is reopened only if its overlap grew by at least 50% `[CAL]` or on the user's request. |
| COR-213 | A scan makes no LLM call and no network call. Its run report (MST-093) records the entity source used, counts, and time. |

### 12.4 The four helpers

Each is a numbered procedure. All are read-only, cost class `free`, and are also run on request through `link_groups`. Entity names are normalized the same way everywhere: Unicode NFKC, case-folded, leading articles and punctuation stripped, whitespace collapsed.

**Helper 1: entity overlap (`entity_overlap(A, B)`)**

1. For each corpus take its entities from the first source available: (a) the T4 entity graph, when it covers at least 80% `[CAL]` of the chunks; (b) the `ner` role run over `subscriptions.link_advisor.sample_chunks` (500 `[CAL]`) chunks chosen evenly by `chunk_seq`; (c) a heuristic with no model: capitalized multi-word spans, all-capitals acronyms of three or more letters, and identifiers with `_` or camelCase. Record the source per corpus and `sampled` when (b) or (c).
2. Count mentions per name as the number of chunks that contain it (`df`).
3. Drop names with `df` below `subscriptions.link_advisor.min_mentions` (2 `[CAL]`), names whose `df` is above `subscriptions.link_advisor.generic_df_max` (0.30 `[CAL]`) of the corpus's chunks, and names of fewer than 3 `[CAL]` characters.
4. `shared` = names kept in both. `overlap = |shared| / min(|E_A|, |E_B|)`. `mass_X` = sum of `df` of shared names in X divided by the sum of `df` of all kept names in X.
5. The pair **passes** when `|shared|` is at least `min_shared_entities` (20 `[CAL]`), `overlap` is at least `min_overlap` (0.10 `[CAL]`) and the smaller `mass` is at least `min_mass` (0.10 `[CAL]`). The size floor stops two tiny corpora from passing on a coefficient alone.
6. Return the counts, the flags and `link_advisor.examples` (10 `[CAL]`) shared names with the largest `min(df_A, df_B)`, each with its `df` in both corpora and one quote per corpus (at most 160 characters `[CAL]`, with an address that carries the version pin, inside the envelope).

Example. A corpus `auth-specs` and a corpus `support-tickets` share `OAuth2` (41 and 17 chunks), `SessionManager` (29 and 12) and `refresh token` (33 and 20). Quotes show the same product thing in both. This pair passes, and is a likely true link. A corpus of chemistry papers and a corpus of car-parts catalogues might share `Mercury` and `Titan`; helper 2 is what tells these apart.

**Helper 2: look-alike names (`false_link_screen(A, B)`)**

1. Take each shared name with at least `context_min_mentions` (5 `[CAL]`) chunks in each corpus. Names with fewer are `unassessed`.
2. For each side, collect the other words in the same sentences as the name (chunk if sentences are unavailable), lowercased, stoplist removed, as a count vector.
3. Weight words by inverse document frequency over the union of both samples and take the cosine `ctx`. Embedding vectors are never used, because the two corpora may use different embedding models (D-032).
4. Label `likely_different` when `ctx` is below `context_min_cosine` (0.15 `[CAL]`), `likely_same` at `context_ok_cosine` (0.30 `[CAL]`) or above, else `uncertain`. If entity types are known on both sides and differ (person against organization), the label is `likely_different` whatever `ctx` is.
5. `false_link_share` = sum of `min(df_A, df_B)` over `likely_different` names divided by the same sum over all assessed names. The pair is `risky` when it is at least `false_link_share_max` (0.30 `[CAL]`).
6. Return each flagged name with the 5 `[CAL]` heaviest context words of each side (inside the envelope), the share, `risky`, and `suggested_exclusions` (the `likely_different` names), which the user can apply with the link (COR-203).

Example. `Mercury` has context words {planet, orbit, transit} in one corpus and {brake, rotor, caliper} in the other: `ctx` near 0, `likely_different`. Linking without excluding it would send a walk from the planet to brake parts.

**Helper 3: cross-corpus multi-hop demand (`multi_hop_demand(A, B)`)**

1. Read the query log (spec 14) for queries with `origin = live` in the last `subscriptions.link_advisor.demand_window_days` (30 `[CAL]`) whose `corpora` list holds both (matched on `corpus_uid`, so a rename inside the window does not split the history). Without a log (`evaluation.log.enabled` false) return `COR_NO_QUERY_HISTORY`.
2. Count a query as **demand** when (a) its shape is `multi_entity` or `comparative` and its returned evidence has at least one item from each corpus in its top 10 `[CAL]`; or (b) it is followed within the re-query window by a `reformulation` of the same agent session (spec 14, section 3.2) whose top results come mostly (at least 50% `[CAL]`) from the other corpus.
3. `share` = demand queries divided by queries that searched both.
4. The pair **passes** when demand is at least `demand_min_queries` (10 `[CAL]`) and `share` is at least `demand_min_share` (0.05 `[CAL]`).
5. Return the counts, up to 10 `[CAL]` shared names (from helper 1) found in the texts of the demand queries, and the demand queries as `query_id`s with shape and corpora. Query text is shown only on the CLI, never in tool output.

**Helper 4: preview (`link_preview(group_spec)`)**

1. Members must be active and visible to the context. A member without a built entity graph (`graph.entities` off or empty) contributes no seeds; it is listed `inactive` with what it needs.
2. Build a test set of up to `preview_max_queries` (50 `[CAL]`) recent live queries that searched at least two members, topped up with the confirmed golden queries (spec 14) of the members.
3. Replay each query twice with `origin = eval`, bypassing the result cache: once with the current groups and once with the proposed group and exclusions, through spec 05's `search_with_links(query, resolved, groups_override)`. Stop at `preview_time_budget_s` (60 `[CAL]`) and report how many were replayed.
4. Per query record the top 10 `[CAL]` before and after, the entities that seeded another corpus (`bridged_seeds`), items gained and lost with their corpus, and any change of confidence level.
5. Summarize: queries changed (count and share), items gained and lost, gain per corpus, the most frequent bridged names, the share of bridges that go through a name helper 2 flagged, and the number of shared terms spec 08 would receive (COR-202).
6. With no test queries, return only step 1 and the shared-name counts and say the effect cannot be measured. The preview writes nothing, makes no LLM call, and leaves no trace in the query-log statistics (`origin = eval`, EVL-005). It returns inline if finished in 5 s `[CAL]`, else as a job of cost class `free`.

| ID | Requirement |
|---|---|
| COR-220 | Each helper is available through `link_groups` with the actions `overlap`, `look_alikes`, `demand`, `preview`, and returns the structures above, including `entity_source` and `sampled`. |
| COR-221 | Helper results are deterministic for fixed inputs: samples are chosen by `chunk_seq` stride, ties by name. A test pins the examples of a fixture pair. |
| COR-222 | Helper 2 never recommends linking. It reports risk. The decision stays with the user (COR-230). |

### 12.5 Applying a link

| ID | Requirement |
|---|---|
| COR-230 | `link_groups` `apply` creates a group, adds a member, or removes a name from `excluded_names` (every change that increases bridging). It needs approval on every call (master section 11). Its approval summary shows the members, their tiers, the exclusions, and the result of helper 4 (the last result for the same members and exclusions if less than `preview_valid_hours` (24 `[CAL]`) old and no member's epoch has changed, else a fresh one run inline within its budget). |
| COR-231 | On a host with no approval mechanism `apply` records a pending approval and does nothing until a person runs `retrellys approve <id>` (MST-133). |
| COR-232 | Actions that reduce bridging need no approval: `unlink` (remove a member, dissolve a group) and adding names to `excluded_names`. They are audited as `link.unlink` and `link.exclude`; dismissing a suggestion as `link.dismiss` (OPS-097). |
| COR-233 | `apply` writes the group, its members and `preview_summary` in one registry transaction, sets the pair's suggestion `applied`, writes an audit event (spec 13) and returns notice `COR_LINK_APPLIED`. It refuses a corpus already in another group (`COR_GROUP_CONFLICT`) and a group of fewer than two members. |
| COR-234 | `dismiss` sets a suggestion `dismissed` with `dismissed_at`. A dismissed pair is not alerted again (COR-212). |
| COR-235 | A group may be created with no preview only on the CLI, with the flag `--no-preview` of `link apply` (PLG-214); approval is still needed. |

### 12.6 Suggestions table

| ID | Requirement |
|---|---|
| COR-240 | `link_suggestions.body_json` holds `entity_overlap`, `look_alikes` (summaries only, at most 20 `[CAL]` flagged names) and `demand`, each with `scanned_at` and the epochs of both corpora. It holds no document text and no query text; quotes and context words are regenerated on request. |
| COR-241 | Suggestions for a pair with a corpus hidden from the context are not returned to that context. |

## 13. Access rules (D-040)

| Rule | Key | Meaning |
|---|---|---|
| Read-only | `access.corpora.<corpus_id>.read_only` (bool, false) | No tool changes the corpus's content or settings. |
| Visible only to profiles | `access.corpora.<corpus_id>.visible_to` (list of profile names, empty) | Empty: everyone sees it. Non-empty: only a server whose context profile is in the list sees it. |

One function, `check_access(context, corpus, action)`, decides. Actions: `see`, `read`, `write_content`, `write_settings`, `delete`.

The action of each tool follows. Spec 10's index (section 10) states the same, and COR-307 requires them to agree. A tool that names several corpora is checked for each.

| Tool (and action) | Access action | Tool (and action) | Access action |
|---|---|---|---|
| `search` | `see` | `tier_status` | `see` |
| `expand` | `read` | `tier_analyze` | `see` |
| `related` | `read` | `tier_set` | `write_settings` |
| `open_source` | `read` | `tier_pin` | `write_settings` |
| `verify_citation` | `read` | `conflict_list` | `read` |
| `feedback` | `see` | `ruling_save` | `read` |
| `corpus_list` | `see` | `ruling_list` | `read` |
| `corpus_info` | `see` | `ruling_revoke` | `read` |
| `subscription_list` | `see` | `model_list` | `see` |
| `subscribe` | `see` | `model_bakeoff` | `read` |
| `unsubscribe` | `see` | `model_assign` (corpus scope) | `write_settings` |
| `status` | `see` | `eval_run` | `read` |
| `job_status` | `see` | `eval_report` | `see` |
| `job_cancel` (`cancel`, `pause`) | `see` | `golden_add` | `write_settings` |
| `job_cancel` (`resume` of a content job) | `write_content` | `config` (corpus scope: reading) | `see` |
| `corpus_create` | `none`: no corpus exists yet | `config` (corpus scope: `set`, `unset`) | `write_settings` |
| `corpus_configure` | `write_settings` | `export_corpus` | `read` |
| `corpus_delete` | `delete` | `import_corpus` (existing target) | `write_content` |
| `link_groups` (`list`, `suggestions`, `overlap`, `look_alikes`, `demand`, `preview`, `unlink`, `exclude`, `dismiss`) | `see`, on each corpus the call names | `snapshot` (`create`, `list`, `pin`, `unpin`) | `read` |
| `link_groups` (`apply`) | `write_settings`, on each member | `snapshot` (`restore`, `delete`) | `write_content` |
| `ingest` | `write_content` | `query_log` (every action) | `see` |
| `sync` | `write_content` | `originals_purge` | `write_content` |
| `document_list` | `read` | `work_next` | `read` |
| `document_remove` | `write_content` | `work_submit` | `read` |

| Other point of enforcement | Access action |
|---|---|
| The resolver (so `search`, `expand` and `related` never reach a hidden corpus), `subscribe`, link advisor output, cards | `see` |
| `kb://` resources (spec 01 returns `DAT_SOURCE_NOT_FOUND`) | `read` |
| The job runner at job start, for any queued `write_content` job; the watcher and scheduled refresh | `write_content` |

| ID | Requirement |
|---|---|
| COR-300 | A hidden corpus is indistinguishable from a missing one to a context without access: same error `COR_CORPUS_NOT_FOUND`, same `unavailable` reason (COR-112), absent from lists, cards, advisor output, group views and the `corpora` list of a package. |
| COR-301 | `read_only` blocks `write_content`, `write_settings` and `delete` with `COR_CORPUS_READ_ONLY` (hint: the user clears the rule through the CLI or the `config` tool). It does not block reading, feedback, the query log, rulings, and derived-index maintenance the worker already owns (embedding backfill, tier builds, card refresh), because these change no source content. It does not block `link_groups` `unlink`, `exclude` and `dismiss` on a read-only member (action `see`: they lower bridging and change no corpus setting, and are audited, COR-232); `link_groups` `apply` is `write_settings` and is blocked for a read-only member. A user who wants a frozen corpus also sets `escalation.mode = manual`. |
| COR-302 | The job runner re-checks `write_content` when it starts a job. A queued ingestion job on a corpus that became read-only is paused with `pause_reason = 'access'` and reported; it does not run. Watching and scheduled refresh skip a read-only corpus. |
| COR-303 | Access keys cannot be changed by `corpus_configure` (`COR_KEY_ELSEWHERE`), a project file (COR-091) or a session. They are changed by the `config` tool (approval on every write) or the CLI. A `read_only` rule never blocks a write of an `access.corpora.*` key, so a rule can always be cleared through `config` (COR-301's hint); a `config` write of any other key of a read-only corpus needs `write_settings` and is blocked. |
| COR-304 | The CLI acts as the owner: it sees every corpus, shows hidden ones flagged `hidden`, and `read_only` blocks it too unless `--override-access` is given, which is audited. |
| COR-305 | A profile name in `visible_to` need not exist. A server with no profile never sees a corpus whose `visible_to` is non-empty. |
| COR-306 | Rename and delete keep the access keys with the corpus (COR-030, COR-042). A corpus created or registered has no rules. |
| COR-307 | The table of this section and spec 10's tool index give the same access action for every tool and action. A test reads both and fails on any difference. For any action, a corpus hidden from the context gives `COR_CORPUS_NOT_FOUND` before the action is compared (COR-300). |

**Limits.** These rules guard against mistakes and tidy what an honest agent sees. They are not security against a hostile local user (master section 1.2). The profile is chosen by the agent's own configuration, so anyone who can edit that configuration, run the CLI, or read the data home with ordinary file permissions can see and change anything. The rules do not encrypt data, do not stop another process opening `corpus.db`, and do not stop an agent copying text it can read. A read-only rule does not stop a user or program writing the files.

## 14. Tools

All tools return errors with `code`, `message`, `retryable`, `hint` (MST-100). Spec 10 gives schemas. Text taken from documents is returned inside the envelope (MST-086). No tool of this section returns a corpus path. The only path any tool returns from inside a corpus directory is the stored original's, from `open_source` with `want = original_path` (spec 01), and spec 15 withholds it for a flagged original (SEC-100).

**`corpus_list`** (query, no approval). Lists corpora the context can see. Inputs: `include_states` (default `active`; also `missing`, `deleting`), `subscribed_only` (default false), `brief_card` (default true). Output per corpus: `corpus_id`, `description`, `state`, tier label, `subscribed` with `layer`, weight and trust, `read_only`, sources, chunks, `linked_group`, brief card. Errors: none for a normal call; `STO_REGISTRY_READONLY` does not fail a read.

**`corpus_info`** (query, no approval). Inputs: `corpus`; `detail` (`basic` default, `full`). Output sections:

| Section | Content |
|---|---|
| Identity | `corpus_id`, `corpus_uid`, `description`, state, location kind, `created_at`, former ids |
| Subscription | Layer, weight and trust for this context, or `not subscribed` |
| Settings | Effective value and layer (`default`, `user`, `corpus`) of each key in section 5, access flags, cloud permission |
| Content | Sources by status, versions by status, chunks, indexed chunks, dead letters, last sync time |
| Index | Tier label and switches in effect, chunks with and without vectors (`coverage`, STO-105, ING-253), graph state, index epoch, worker state and job counts |
| Models | Each role's assigned model with fingerprint (MOD-244), the embedder pick and why (MOD-072), the count of derived artifacts of each role made by a model other than the current one (MOD-151), the size of any retired index (MOD-152) |
| Storage | Originals count, stored bytes, logical bytes, purged and not stored (DAT-057); `full` adds `disk_usage` by category (STO-301) |
| Card | Stored and live parts (section 6) |
| Links | Group, excluded names, open suggestions |

Errors: `COR_CORPUS_NOT_FOUND`, `COR_CORPUS_MISSING` (still returns identity and the state).

**`corpus_create`** (admin, no approval). Section 3.2. Inputs: `corpus_id`, `description`, `path`, `register_path`, `as_id`, `ingest.chunk.tokenizer` (optional), `size_hint_bytes` (optional), `setup_from_project`. Output: `corpus_info` of the new corpus. Errors: `COR_ID_INVALID`, `COR_ID_EXISTS`, `COR_PATH_INVALID`, `STO_PATH_NETWORK`, `STO_PATH_SYNCED`, `STO_CORPUS_DUPLICATE_UID`.

**`corpus_configure`** (admin, no approval). Inputs: `corpus`; `set` (map of key to value); `unset` (keys, which return to the user or built-in value); `add_authority_rule`, `remove_authority_rule`; `description`; `rename_to`; `relocate_to`; `forget_aliases` (a boolean: release every former id of the corpus); `refresh_card`. Output: the keys changed with old and new values, whether the epoch was raised, jobs queued (card refresh, reclassification). Errors: `COR_CORPUS_NOT_FOUND`, `COR_CORPUS_READ_ONLY`, `COR_KEY_UNKNOWN`, `COR_KEY_ELSEWHERE`, `COR_KEY_FIXED`, `COR_VALUE_INVALID`, `COR_CONSENT_REQUIRED`, `COR_ID_EXISTS`, `COR_PATH_INVALID`. A change of the cloud permission is reported with the sentence of SEC-176.

**`corpus_delete`** (admin, approval on every call). Section 3.4. Inputs: `corpus`; `mode` (`delete`, `unregister`); `dry_run` (returns the summary of COR-040 only). Output: what was removed and freed. Errors: `COR_CORPUS_NOT_FOUND`, `COR_CORPUS_READ_ONLY`, `COR_CORPUS_BUSY` (retryable), `COR_APPROVAL_DECLINED`, `COR_MODE_INVALID` (a `mode` other than `delete` or `unregister`, or `unregister` of a corpus that is not `external`, COR-041).

**`subscription_list`** (query, no approval). Output: `ResolvedSubscriptions` (COR-117), the available but unsubscribed corpora the context can see, and notices. The one input, `verbose` (default false), adds each consulted layer's own entries.

**`subscribe`** (query, no approval). Inputs: `corpus`, optional `retrieval_weight`, `trust_tier`. Adds a session `add` operation. Output: the resolved entry, whether it was already subscribed and in which layer, the number of entries now. Errors: `COR_CORPUS_NOT_FOUND` (also for a hidden corpus), `COR_CORPUS_MISSING`, `COR_WEIGHT_INVALID`, `COR_VALUE_INVALID` (unknown tier), `COR_TRUST_NOT_ALLOWED`.

**`unsubscribe`** (query, no approval). Inputs: `corpus` (or `all` with `revert`), `revert` (default false). Without `revert` it adds a session `drop`; with it, it removes the session operation so lower layers apply again. Output: the new set and `was_subscribed`. Dropping a corpus no layer includes is a no-op, not an error. Errors: `COR_CORPUS_NOT_FOUND`.

**`link_groups`** (admin; `apply` needs approval on every call). Inputs: `action` (`list`, `suggestions`, `overlap`, `look_alikes`, `demand`, `preview`, `apply`, `unlink`, `exclude`, `dismiss`), `corpora`, `group`, `names`, `suggestion`. `names` is the list of names to add for `exclude`, and for `apply` the group's `excluded_names` after the call. Outputs follow section 12. Errors: `COR_CORPUS_NOT_FOUND`, `COR_GROUP_NOT_FOUND`, `COR_GROUP_CONFLICT`, `COR_NO_QUERY_HISTORY`, `COR_SUGGESTION_NOT_FOUND`, `COR_APPROVAL_DECLINED`, `COR_CORPUS_READ_ONLY` (for `apply` with a read-only member).

| ID | Requirement |
|---|---|
| COR-320 | `corpus_list`, `corpus_info` and `subscription_list` read the registry and counts in one read transaction each and return in under 1 s `[CAL]` for 50 corpora on the reference laptop, without opening any vector file. `corpus_info` `basic` runs no `dbstat` query. |
| COR-321 | Every tool in this section emits one telemetry event (MST-110, stage `corpus`, `subscription` or `link`) with outcome and latency. |
| COR-322 | Every write of these tools writes an audit event (spec 13), except `subscribe` and `unsubscribe`, which are session-only. |

## 15. Configuration keys

Spec 12 compiles these. Roots follow master section 10; card and advisor keys sit under `subscriptions` because master section 10 has no corpus root (open point 3). Groups and profiles live in the registry and are shown by `config explain` as read-only entries.

| Key | Type | Default | Meaning |
|---|---|---|---|
| `subscriptions.default` | list of tables | empty | User default set: entries `{corpus, retrieval_weight, trust_tier}`. |
| `subscriptions.profile` | text | unset | Profile served when neither argument nor variable names one. |
| `subscriptions.auto_subscribe_new` | bool | true | Add a new corpus to the default set. |
| `subscriptions.allow_high_trust_overrides` | bool | false | Let the session and project layers set `high` (COR-122). User config only. |
| `subscriptions.project_file.enabled` | bool | true | Read `.retrellysrag.toml`. |
| `subscriptions.project_file.max_depth`, `.max_bytes` | int | 10, 65536 `[CAL]` | Parent levels searched; largest accepted file. |
| `subscriptions.cards.topics`, `.headings`, `.sample_chunks` | int | 12, 20, 2000 `[CAL]` | Topics, sample headings, chunks read to build a card. |
| `subscriptions.cards.max_seconds`, `.min_interval_minutes`, `.brief_chars` | int | 20, 60, 400 `[CAL]` | Card build limit; smallest gap between refreshes; brief card length. |
| `subscriptions.cards.refresh_fraction`, `.refresh_min_changed` | float, int | 0.10, 500 `[CAL]` | Change share, or changed sources, that trigger a refresh. |
| `subscriptions.cards.llm_summary` | bool | false | Add a paid one-paragraph summary (COR-087). |
| `subscriptions.link_advisor.enabled` | bool | true | Run scans and alerts. |
| `subscriptions.link_advisor.scan_interval_days`, `.min_chunks`, `.sample_chunks` | int | 7, 200, 500 `[CAL]` | Gap between scans of a pair; smallest corpus scanned; chunks sampled when no graph exists. |
| `subscriptions.link_advisor.min_mentions`, `.generic_df_max` | int, float | 2, 0.30 `[CAL]` | Smallest `df` of a kept name; largest `df` share. |
| `subscriptions.link_advisor.min_shared_entities`, `.min_overlap`, `.min_mass` | int, float, float | 20, 0.10, 0.10 `[CAL]` | Helper 1 floors. |
| `subscriptions.link_advisor.context_min_mentions`, `.context_min_cosine`, `.context_ok_cosine`, `.false_link_share_max` | int, float, float, float | 5, 0.15, 0.30, 0.30 `[CAL]` | Helper 2: smallest assessed name; `likely_different` below, `likely_same` at or above; `risky` share. |
| `subscriptions.link_advisor.demand_window_days`, `.demand_min_queries`, `.demand_min_share` | int, int, float | 30, 10, 0.05 `[CAL]` | Helper 3. |
| `subscriptions.link_advisor.preview_max_queries`, `.preview_time_budget_s`, `.preview_valid_hours` | int | 50, 60, 24 `[CAL]` | Helper 4: test set size; time limit; age limit of a reused preview. |
| `subscriptions.link_advisor.examples`, `.max_alerts_per_session` | int | 10, 2 `[CAL]` | Examples returned; alerts per session. |
| `access.corpora.<corpus_id>.read_only` | bool | false | Read-only corpus. |
| `access.corpora.<corpus_id>.visible_to` | list of text | empty | Profiles that may see the corpus. |

`[CAL]` throughout: no published evidence sets an entity-overlap bar for linking corpora. They are calibrated with the preview and the query log of real use (D-036).

## 16. Failure behaviour and logging

| ID | Requirement |
|---|---|
| COR-400 | A failure in this subsystem on the query path (registry unreadable, project file invalid, profile missing, entry unresolved) degrades to the layers and entries that work, adds a notice, and never fails the query (MST-102). If the registry cannot be opened the resolver returns no entries and `search` returns `QRY_NO_SUBSCRIPTIONS` with the registry's error in the hint. |
| COR-401 | Lifecycle operations log at info: operation, `corpus_id`, `corpus_uid`, counts, duration. A failed alias rewrite, a stale config key (COR-032) and a skipped subscription log at warning. No log line holds a path (EVL-017). |
| COR-402 | Notice codes of this file: `COR_ALIAS_USED`, `COR_CORPUS_MISSING`, `COR_PROFILE_NOT_FOUND`, `COR_SUBSCRIPTION_SKIPPED`, `COR_PROJECT_FILE_INVALID`, `COR_PROJECT_KEY_IGNORED`, `COR_PROJECT_SECRET_SUSPECTED`, `COR_PROJECT_CORPUS_MISSING`, `COR_TRUST_CAPPED`, `COR_LINK_SUGGESTED`, `COR_LINK_APPLIED`. Each appears once per session for each corpus it names (MST-083, MST-201); `COR_LINK_SUGGESTED` appears once per pair (section 12.2), and `COR_LINK_APPLIED` is the result of an `apply` call and is returned on every successful one. The notice for a bad project-file value is spec 12's `CFG_KEY_IGNORED` (COR-091). |

## 17. Milestones (D-041) and needs from other specs

| Milestone | Delivers | Why then |
|---|---|---|
| M1 | Corpus lifecycle and the tools `corpus_list`, `corpus_info`, `corpus_create`, `corpus_configure`, `corpus_delete`; registry columns; the settings inventory; all four subscription layers, the resolver, `subscription_list`, `subscribe`, `unsubscribe`; the project file; named profiles; the server context; weight and trust storage; access rules and `check_access`; COR-084 in part: the live part of the card (size, tier, coverage), and a brief card of live fields with `card_reason = "not_built"` | The first usable release needs corpora and the goal MST-004 (agents subscribe to a subset). Access checks must sit in every tool handler from the first admin tool; adding them later would mean revisiting each one. |
| M2 | Corpus cards (stored part: COR-080 to COR-083, COR-085, COR-086), and the rest of COR-084 (the brief card's first topics and `date_range`); `refresh_card` takes effect (in M1 it is accepted and queues nothing); `authority` rules through `corpus_configure` (COR-066); the refusal half of COR-063 | The date range uses spec 08's date selection (CFL-102), delivered in M2. Until then `corpus_list` returns live counts, tier, coverage and the description, with no formats, topics or dates. The first keys that need consent (`conflicts.detection`, `conflicts.adjudication`) arrive with `conflicts.*` in M2, and no consent flow exists yet, so the refusal is unconditional. |
| M4 | The completion half of COR-063 (a consent key set through elicitation in the same call) | Needs the consent flow of CFL-043 and spec 15. |
| M5 | Linked groups, `link_suggestions`, the advisor, `link_groups`, `shared_terms`; COR-050 (one group per corpus) and COR-205 | Bridging acts through the entity graph, which arrives with T4 (M5). Before it a group would change nothing, and the helpers have no graph to read; COR-200 holds trivially in M1 to M4. The member index of the registry is created earlier, but the one-group rule is enforced by the code that adds a member, and only `link_groups` `apply` does that. |
| M6 | Optional card summary (COR-087) | Needs the `summarize` role, which spec 09 and the roadmap place with T5 (M6), and the consent flow of CFL-043 and spec 15 (spec 16 open point 14). |

| Need | From | Met by |
|---|---|---|
| Confirm the corpus configuration layer is `corpus_settings`; say which settings affect queries | Spec 02 open point 4, STO-151 | Section 5, COR-060 to COR-062 |
| Content of `profiles`, `linked_groups`, `linked_group_members`; lifecycle columns of `corpora` | Spec 02 section 3 | Section 4 |
| Creation, registration, deletion, rename, missing path | STO-015 to STO-017 | COR-010, COR-030, COR-041, COR-044, section 3.2 |
| `source` authority rule added and removed by hand; no tagging tool | CFL-111, spec 08 open point 5 | COR-066 |
| Trust tier of a subscription available for every evidence item | Spec 08 section 8.2, CFL-118 | COR-116 |
| Shared entity names of a linked group count as shared terms | Spec 08 section 4.2 | COR-202 |
| `corpus_info` reports artifacts made by another model and the retired index size | MOD-151, MOD-152 | Section 14 (`Models`) |
| `corpus_info` reports chunks with and without vectors | ING-253 | Section 14 (`Index`), section 6 live part |
| Agent identity: host name and version, process session id, profile served | EVL-002 | Section 7, COR-100 |
| A project file cannot switch off approval for any tool | MST-134 | COR-091, COR-092 |
| Access errors for a read-only corpus; "not visible under access rules" | Spec 03 section 18; DAT `open_source` | Section 13, COR-300, COR-301 |
| Purge of the query log when a corpus is deleted | EVL-013 | COR-042 |
| Embedder assignment and tokenizer at creation | MOD-070, MST-127, ING-006 | Section 3.2 step 3 |

Interfaces: this file **offers** `resolve_subscriptions`, `trust_of`, `bridge_allowed`, `groups_for`, `shared_terms` (to 04, 05, 08), `get_cloud_permission` and `set_cloud_permission` (15, 13), `check_access` (every tool handler, spec 10) and `link_suggestion_count` (11, 13). It **calls** `search_with_links(query, resolved, groups_override)` (05), `entity_names(corpus, limit)` (04), `pick_embedder` (09), `before_delete` and the audit writer (13), `choose_document_date` (08), the query-log read API (14), and the secret scan and cloud-permission prompt (15).

## Open points

1. **Settings writes by any process.** Settled: STO-053 now lists `corpus_settings` writes among the writes any server process may make, and spec 02's jobs accept `pause_reason = 'access'`.
2. **New registry table.** Settled: spec 02 section 3 lists `link_suggestions`.
3. **Configuration root for corpus-level keys.** Settled: cards and the advisor stay under `subscriptions`, and master section 10 now says that root covers them.
4. **Embedder pick with no size.** Settled: the sizing tokenizer is fixed at creation without waiting for the pick (MOD-075), and the pick runs at creation only when a size hint is given, otherwise at the first ingestion (MOD-070, section 3.2 step 3).
5. **`history_searchable` turned off.** Settled: spec 01 (DAT-074) says turning it off removes superseded versions from the indexes through a job, and keeps them until they expire.
6. **Switch key names.** Settled: CFG-041 keeps `tiers.tier` and `tiers.switches."<switch>"` for all files.
7. **High-trust cap (COR-122).** D-024 puts the trust tier on every layer's entry. This file lets the session and project layers lower trust but not raise it, because repository content or an injected agent could otherwise steer conflict resolution (research 02, section 6.3, pitfall B5). The owner should confirm this reading of D-015 and D-024.
8. **Session identifier form.** Settled: `session_id` is `ses_` + UUIDv7 (master section 5).
9. **Unmeasured behaviour.** That `roots/list` arrives on hosts other than Claude Code, the exact form of the `clientInfo` fields on each host, and `CLAUDE_PROJECT_DIR` on hosts that are not Claude Code come from documentation (research 06, sections 1, 2 and 4), not tests. The fallbacks of section 7 cover the failure cases. Linking thresholds are guesses until real corpora have been scanned.
10. **Bad weight or tier in a stored layer (COR-120, COR-091).** The text applies the pattern of CFG-110 and COR-123: the bad field takes its default, the entry stays, and a notice says so. The alternative is to skip the whole entry, which is stricter but removes a corpus from queries because of a typo. The owner should confirm; recommendation: keep the default.
11. **A hidden corpus's id through `corpus_create`.** `corpus_create` has access action `none` (spec 10), so a `corpus_id` that belongs to a hidden corpus returns `COR_ID_EXISTS`, which confirms the corpus exists (COR-300 says a hidden corpus looks missing). Options: accept it, because access rules are not security (section 13, Limits); or have `corpus_create` return a different refusal that does not name the cause. Recommendation: accept. Spec 10 follows it (API-124) until the owner decides (owner question 33 (b)).
