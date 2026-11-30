# 13 - Operations

| | |
|---|---|
| Status | approved |
| Last changed | 2026-11-29 |
| Implements decisions | D-010 (consent side), D-016 (purge, store size), D-021 (rulings that travel, section 9), D-026, D-039 (cloud permission step and request kind, sections 4 and 6), D-040 (snapshots, audit trail, spend budgets, near-duplicate report), D-041; D-054, D-055, D-057, D-058; D-071; D-077; D-085; D-090; D-092; D-098, D-099 |
| Requirement prefix | `OPS` |
| Depends on | `00-master-spec.md`, `01-data-model-and-provenance.md`, `02-storage.md`, `03-ingestion.md`, `04-retrieval-tiers.md`, `07-corpora-and-subscriptions.md`, `08-conflict-resolution.md`, `09-models-and-providers.md`, `14-evaluation-and-telemetry.md`; interfaces to 05, 06, 10, 11, 12, 15, 16 |

## 1. Purpose

This file defines what a person or an agent sees and can do to run the system: the user's view of jobs, the one consent procedure and standing budgets, the spend ledger and caps, pending approvals, the audit trail, export and import bundles, snapshots and restore, the near-duplicate report, purging stored originals, disk-usage reporting, `status` and `doctor`, upgrades and the removal of data. Storage owns the job queue, the worker lease and the repair and copy primitives (spec 02); this file calls them and does not respecify them. It owns the tools `status`, `job_status`, `job_cancel`, `export_corpus`, `import_corpus`, `snapshot` and `originals_purge` (section 17). Operations that have no catalog tool (`approve`, `doctor`, `clean`, `audit`, `budget`, `duplicates`, `originals restore`, `uninstall`) are CLI commands: this file names them and gives behaviour, spec 11 gives syntax, and the CLI offers every operation (MST-130). Research basis: research 04, section 10; research 05, section 5.

## 2. Registry tables

Spec 02 section 3 fixes the keys of `audit_events`, `spend_ledger`, `budgets` and `snapshots`. This section defines the rest, and the migration that creates each table adds these typed columns and indexes. Columns marked `body` live in `body_json`.

| Table | Columns | Meaning |
|---|---|---|
| `audit_events` | `event_id` (UUIDv7, key), `at`, `action` (indexed), `corpus_uid` (null, indexed); body: `actor_kind`, `actor`, `session_id`, `proposer`, `approval`, `approval_id`, `outcome`, `job_id`, `detail` | Section 7 |
| `spend_ledger` | `entry_id` (UUIDv7, key), `at`, `corpus_uid` (null), `job_id` (null), `query_id` (null), `cost_usd`, `cost_basis`; body: `entry_kind`, `adjusts`, `corpus_id` (display only), `source_kind`, `job_kind`, `session_id`, `agent`, `role`, `provider`, `model`, `model_fingerprint`, `input_tokens`, `output_tokens`, `cached_read_tokens`, `cache_write_tokens`, `batch`, `items`, `price_as_of` | Section 5 |
| `budgets` | `budget_id` (key: `<scope>\|<period_key>`), `scope` (`all`, `corpus:<corpus_uid>`, `standing:<corpus_uid>`), `period_key` (`YYYY-MM` or `YYYY-MM-DD`, both UTC, or `total`), `reserved_usd`, `spent_usd`, `items_reserved`, `items_spent`, `rev`, `updated_at`; body: `soft_notified_at` | Counters only. Money counters sit in `YYYY-MM` and `total` rows; delegated-item counters sit in the `YYYY-MM-DD` rows `all\|<day>` and `standing:<corpus_uid>\|<day>` and use only `items_reserved` and `items_spent` (OPS-041). The caps themselves are configuration (section 18) |
| `budget_reservations` | `job_id` and `budget_id` (key together), `reserved_usd`, `items`, `created_at` | What one job holds in each `budgets` row it reserved in (OPS-042) |
| `snapshots` | `snapshot_id` (key), `corpus_uid`, `name`, `kind`, `state`, `pinned`, `created_at`, `size_bytes`; body: `corpus_id` (display), `reason`, `created_by`, `index_epoch`, `plugin_version`, `schema_version`, `counts`, `exclusive_bytes`, `note` | Section 10 |

Master section 5 leaves the identifiers of one spec's tables to that spec, so they are defined here. `event_id` and `entry_id` are UUIDv7 strings. `budget_id` is as shown in the `budgets` row. `consent_ref` is the `event_id` of the audit event that records a consent decision (OPS-030). `snapshots.kind` is `manual` or `auto`, and `state` is `building` or `complete` (OPS-151); a pre-migration copy is listed as `kind = migration` but has no row (OPS-157).

| ID | Requirement |
|---|---|
| OPS-001 | These tables are in the registry, are neither exported nor snapshotted, and outlive a corpus restore and a corpus deletion (spec 02, section 3). |
| OPS-002 | They hold no query text, no document text, no secret value and no file system path. Corpora are named by `corpus_uid`, with `corpus_id` kept for display only. |
| OPS-003 | Writes are short `BEGIN IMMEDIATE` transactions (STO-030). With a read-only registry, an operation that must write them is refused with `STO_REGISTRY_READONLY` (STO-034); read-only tools still answer. |
| OPS-004 | A `snapshot_id` is `sn_` plus a UUIDv7. A `budgets` row changes only by compare-and-set on `rev` (`UPDATE ... WHERE budget_id = ? AND rev = ?`), so two processes cannot both reserve the last of a cap. |

## 3. Jobs for the user

Storage defines the queue, states, `control`, `pause_reason`, checkpoints and the lease (STO-160 to STO-168, STO-190 to STO-198). The `pause_reason` values are `deferred` (ING-290), `consent`, `access` (COR-302), `disk` (STO-288) and `budget` (OPS-060, added here). A **transient job** is one that has no durable row because it runs in one process and has no corpus database to hold it yet or any longer: dry runs (ING-032), import, restore and the near-duplicate report. It has the fields of MST-090, lives in process memory and shows `durable = false`. If its process exits it is lost and is run again.

**`job_status` for one job** returns:

| Field | Content |
|---|---|
| Identity | `job_id`, `kind`, `corpus`, `cost_class`, `state`, `pause_reason`, `control` (a pending cancel or pause request), `requested_by`, `created_at`, `started_at`, `finished_at`, `attempts`, `durable` |
| Progress | `units_done`, `units_total` (null when unknown), `percent`, `current_unit` (an address or batch number, never a path), `elapsed_s` |
| Estimate | `estimate` as approved or shown at start (items, time, tokens, USD, `basis`), and `eta_s` computed from the observed rate |
| Worker | `holder_id`, `holder_kind` (`server` or `worker`), `pid`, `generation`, `heartbeat_age_s`, or `none` |
| Failures | `dead_letter_count`, `error_code`, `error_message` |
| Spend | `spent_usd` and `reserved_usd` from the ledger for this job; for delegated work the counts of MOD-027 |
| Report | The run report (MST-093): counts per stage, timings, tokens and cost, peak memory where known, dead-letter list |

| ID | Requirement |
|---|---|
| OPS-010 | `job_status` is read-only except for the sweep of expired work-item leases (MOD-022). Given a `job_id` it returns the fields above. Given none it returns a list, newest first: every job that is not final, plus final jobs from the last `data.jobs.status_window_h` hours (24 `[CAL]`), filtered by `corpus`, `state` and `kind`, at most `limit` rows (20 `[CAL]`, at most 100 `[CAL]`). A list row holds identity, `percent`, `eta_s`, `dead_letter_count` and `spent_usd`. |
| OPS-011 | The list ends with one **worker summary per corpus**: holder (or `none`), heartbeat age, and counts of `queued`, `running` and `paused` jobs by `pause_reason`. When any job is `queued` or `running` and no holder exists, it adds the notice `STO_NO_WORKER` with the hint that any agent session, or `retrellys worker`, takes the lease within `data.worker.election_poll_s` (STO-194). |
| OPS-012 | `eta_s` is null until at least 5 units `[CAL]` are done. After that it is remaining units times the mean seconds per unit of the last 20 units `[CAL]`. For delegated work it is the accept-rate estimate of MOD-027. |
| OPS-013 | The run report appears as a summary (counts, duration, tokens, cost, dead-letter count) for a final job, and in full with `detail = full`, where the dead-letter list is paged (`limit` 50 `[CAL]`, `cursor`). A report is available for `data.jobs.retention_days` (STO-168). A job with a pending approval carries `approval_id` and the line "waiting for `retrellys approve <id>`". |
| OPS-014 | Jobs of a corpus the caller may not see (COR-300) are omitted from lists and return `OPS_JOB_NOT_FOUND` by id, so a hidden corpus is indistinguishable from a missing job. |
| OPS-015 | `job_cancel` takes `job_id` and `action` (`cancel`, `pause`, `resume`) and an optional `reason`. A `queued` job changes state at once, and a `paused` job is cancelled at once (D-058, STO-164); a `running` job changes at its next checkpoint, after the unit in progress commits (STO-164), and until then `job_status` shows `control`. A job in `succeeded`, `failed` or `cancelled` returns `OPS_JOB_FINAL`. A user `pause` records `pause_reason = deferred` with the request, and the pause keeps it whenever it is applied (STO-164). |
| OPS-016 | Cancelling keeps every committed unit: nothing is rolled back and a partial result stays usable. The job writes its run report, releases its budget reservation (OPS-059) and, if a provider batch is open, asks the provider layer (spec 09) to cancel it and records the spend the provider reports for finished requests. A cancelled job that waits for an approval also closes that approval (OPS-089). |
| OPS-017 | `resume` acts on a `paused` job by its `pause_reason`. `deferred`: the job becomes `queued`. `consent`: `resume` never makes the job `queued` itself. It reads the job's `wait_for` (OPS-089) and puts that wait's own question again: `cost` and `overrun` run the consent procedure (section 4) for the job's class and estimate; `cloud_permission` runs spec 15's prompt (OPS-088); `download` repeats the model's download request of MOD-180 through spec 09, never through `request_consent`, so a `free` job cannot skip MOD-180. The result is an outcome, not an error: `queued` after an approval, or `pending` with `approval_id` and notice `OPS_APPROVAL_PENDING`; a decline is `OPS_CONSENT_DECLINED` (`MOD_DOWNLOAD_DECLINED` for a download) and ends the job as OPS-089 says. `budget`: re-runs the budget check on the remaining estimate (OPS-057); a failure returns `OPS_BUDGET_EXCEEDED` and the job stays `paused`. `access`: re-checks `write_content` (COR-302); a read-only corpus returns `COR_CORPUS_READ_ONLY` and the job stays `paused`. `disk`: the job becomes `queued` and pauses again if the write still fails (STO-288). A job that is not `paused`, or a question that cannot be asked or recorded (read-only registry), returns `OPS_RESUME_BLOCKED` with the reason. |
| OPS-018 | `job_cancel` writes an audit event (OPS-090). A `cancel` or `pause` of a transient job stops its process-local task at the next unit. |

## 4. Consent and standing budgets

Master spec 6.3 defines the cost classes. Every `paid`, `delegated` and `cpu-heavy` operation, and every destructive confirmation named in this file, goes through one function, `request_consent(request)`. The exception is query time, which has two consent paths and no other, both stated in OPS-043: a paid step inside a query (the caller consents by choosing `deep`, a per-query budget or answer mode, D-036, D-003, and OPS-061 checks it) and the conflict judge (the corpus's recorded consent). The request carries: `operation` (job kind, query step, or `tier_change` for a tier change that permits later paid work: it enqueues and reserves nothing in `lazy` mode, ESC-118; spec 06 also owns the job kinds `escalation_review` and `tier_probe`; spec 09 gives the class of each of its operations in MOD-188: the timing run, an embedder-switch build, a local bake-off and a local bulk run are `cpu-heavy`, gate 2 of an API role is `paid`), `corpus`, `cost_class`, `estimate` (spec 09, `estimate`: items, `time_s`, tokens, `cost_usd` low and expected, `basis`, `price_as_of`, `price_stale`), `origin` (`user_call`, `escalation`, `lazy_promotion`, `regeneration`, `evaluation`, `bakeoff`, `ingestion_handoff`, `restore`, `import`, `purge`, `export`, `delete`, `configure`, `golden_draft`, `model_gate`, `judge_call`, `system`), `mode` (`lazy`, `eager`, `one_off`), `requested_by`, and `parameters`. OPS-020 gives the `origin` and `mode` of every caller. A model download is not a `request_consent` call: it has its own approval (MOD-180, OPS-089).

Procedure:

1. `free`: return `approved` with no record. A `cpu-heavy` request whose estimate is at most `budgets.consent.cpu_heavy_ask_minutes` (30 `[CAL]`; `0` means always) returns `approved_told`: the estimate goes back to the caller and the job starts unless it was started `defer`red or the user cancels (ING-290). A longer one skips steps 2 to 5 and asks at steps 6 and 7, showing time, not money (D-092); a `tier_set` approval that already showed the estimate counts as that answer (ESC-118).
2. For `paid` and `delegated`: ask spec 15 for the corpus's cloud permission (MST-021, D-039). `local_only` refuses with the spec 15 error and no cost question is asked; `unset` triggers the D-039 prompt first.
3. Run the budget check (section 5) for the **reservation amount**: the expected `cost_usd` of a `paid` request, the item count of a `delegated` one, and 0 for a `tier_change` in `lazy` mode (it enqueues nothing, ESC-118), for which the check only refuses when a cap is already past its hard limit. A hard limit refuses with `OPS_BUDGET_EXCEEDED`.
4. If a standing budget covers the request (OPS-037), return `approved` with `approval = standing_budget` and reserve the reservation amount.
5. If the user pre-approved the tool (MST-134), return `approved` with `approval = preconfigured`, reserve the reservation amount, and audit it.
6. If the host supports elicitation, ask and wait. `accept` with `confirm` true is approved and reserves the reservation amount; `accept` with `confirm` false and `decline` are `refused` (`OPS_CONSENT_DECLINED`, not retryable); `cancel`, no answer within `data.approvals.elicit_timeout_s` and an elicitation error are `deferred` (API-096, MST-133).
7. If the host does not support elicitation (MST-133), or the answer was `deferred`: record a pending approval (section 6), and if the request is for a job, enqueue it `paused` with `pause_reason = consent` and its `wait_for` and `approval_id` set (OPS-089). Return `pending` with the notice `OPS_APPROVAL_PENDING`. Nothing runs and nothing is reserved until a person approves. A request with no job (a `tier_change`, a destructive confirmation) records the approval only. Steps 4, 5 and 7 do not apply to the origins `configure` and `judge_call` (OPS-043).

**Origin and mode of each caller** (OPS-020). `mode = lazy` is a job made on first need under a lazy switch; `eager` is one job over everything that lacks the asset, or ingestion's hand-off for added chunks; `one_off` is a named operation started by one call that no switch rule governs. A standing budget covers `lazy` only (OPS-037).

| Caller (owner) | `origin` | `mode` |
|---|---|---|
| `prefix`, `extract`, `community_reports`, `graph_update`, `figure_describe` on first need (spec 04, TIR-007) | `lazy_promotion` | `lazy` |
| Regeneration of a stale or tombstoned artifact (spec 04) | `regeneration` | the switch's mode |
| A switch set `eager`; the asset jobs of an applied tier change (spec 04, spec 06) | `user_call`, or `escalation` when spec 06 asked | `eager` |
| Ingestion's hand-off under an `eager` switch (spec 04) | `ingestion_handoff` | `eager` |
| `graph_rebuild` (spec 04); the T4 trial build (ESC-081) | `user_call`; `escalation` | `one_off`; `lazy` |
| `build_subset` (spec 04) | `escalation` | `one_off` |
| `tier_change` of `tier_set` or an applied recommendation (ESC-112, ESC-118) | `user_call` or `escalation` | `lazy` or `eager` as ESC-118 says |
| `eval_run` (spec 14) | `evaluation` | `one_off` |
| `golden_add` with LLM drafting (EVL-170) | `golden_draft` | `one_off` |
| `model_bakeoff` (MOD-140) | `bakeoff` | `one_off` |
| Gate 2 of an API role (MOD-188) | `model_gate` | `one_off` |
| Embedder switch build, rollback coverage job, timing run, local bulk run (MOD-188) | `user_call`; `system` when the plugin starts it (the timing run after a download, MOD-187) | `one_off` |
| `snapshot` restore and delete; `import_corpus` with `replace`; `export_corpus` with `overwrite`; `originals_purge`; `corpus_delete` | `restore`; `import`; `export`; `purge`; `delete` | `one_off` |
| `export_corpus` confirmations (SEC-102, SEC-291) | `export` | `one_off` |
| `corpus_configure` with a consent key (COR-063) | `configure` | `one_off` (OPS-043) |
| A per-call override of the conflict judge to `llm` (CFL-043) | `judge_call` | `one_off` (OPS-043) |

| ID | Requirement |
|---|---|
| OPS-020 | Every caller of `request_consent` sets the `origin` and `mode` of the table above, and the request carries no other value. A contract test calls each row and checks that the request validates. |
| OPS-030 | The job enqueue path and the worker's claim refuse a `paid` or `delegated` job without a `consent_ref`: the `event_id` of the audit event that records the decision (`consent.approved`, OPS-032; the standing-budget and preconfigured events of OPS-040 and OPS-087 count). No other code path starts such work, query-time paid steps excepted (OPS-043, OPS-061). The refusal is `OPS_CONSENT_REQUIRED`. A contract test enqueues one of each class without a reference and expects a refusal. |
| OPS-031 | The elicitation or approval screen shows: what will run, on which corpus, how many items, time (low to expected), tokens, and cost in USD as a range with its `basis`, the price date when stale (MOD-221), the remaining monthly and corpus headroom, whether it is covered by a standing budget, and what happens on decline. Delegated work states that it spends the user's session capacity and not money (MOD-028). |
| OPS-032 | Each decision writes an audit event (`consent.approved`, `consent.declined`, `consent.deferred`) with the operation, corpus, estimate, `approval` kind and approver, and the job stores the event's `event_id` as its `consent_ref`. The event is written before the job is enqueued or resumed; if it cannot be written after the retries of OPS-093, the job is refused (the one place where an audit failure fails the action, because `consent_ref` would point at nothing). An approval covers only the job and estimate shown. |
| OPS-033 | The overrun measure is the approved expected cost in USD for a `paid` job and the approved item count for a `delegated` job. A job runs up to `budgets.consent.overrun_factor` (1.2 `[CAL]`) times that measure. Past it the job pauses at the next checkpoint with `pause_reason = consent` and `wait_for = overrun`, and asks again with the updated estimate (OPS-089). A bake-off and an evaluation run pause and ask in the same way (MOD-141, EVL-171, D-085); both use `models.bakeoff.overrun_factor` (1.2 `[CAL]`, spec 09) in place of `budgets.consent.overrun_factor`. |
| OPS-034 | A destructive confirmation (snapshot restore and delete, import with `on_exists = replace`, export with `overwrite`, originals purge, corpus deletion, document removal, query-log purge; MST-134) uses steps 6 and 7 with the summary of what will be lost in place of an estimate, and never steps 4 or 5: neither a standing budget nor a pre-approval covers a destructive action (D-054). The confirmations of SEC-102 and SEC-291 (an export that includes flagged originals, or text in which the rescan found secrets) use steps 6 and 7 only, and no pre-approval covers them (SEC-198). |
| OPS-035 | A `cpu-heavy` job started `defer`red is `paused` with `pause_reason = deferred`, and `resume` starts it (OPS-017). The estimate is stated in every `cpu-heavy` result (MST-014). A job waiting for a model download approval (MOD-186) is `paused` with `pause_reason = consent` and `wait_for = download`; the download keeps its own approval (MOD-180) whatever the job's class, and `resume` never skips it (OPS-017, OPS-089). |
| OPS-036 | A **standing budget** is a per-corpus allowance under which named kinds of lazy work run without a question (D-010, TIR-121). It is configuration: `budgets.corpora.<corpus_id>.standing` with `kinds`, `usd_per_period`, `max_job_usd`, `delegated_items_per_day`, `expires` (section 18). It is off by default. |
| OPS-037 | A standing budget covers a request only when all hold: `origin` is `lazy_promotion` or `regeneration` with `mode` `lazy`, or `origin` is `ingestion_handoff` with `mode` `lazy` or `eager` (D-098); the job kind is in `kinds` (the job kinds named by specs 03 and 04: `prefix`, `extract`, `community_reports`, `figure_describe`, `graph_update`); the expected cost is at most `max_job_usd` and at most the unspent allowance of the period; delegated items fit `delegated_items_per_day`; the corpus's cloud permission is `allow`; it has not expired; and neither the corpus cap nor the monthly cap is past its soft limit (OPS-056). |
| OPS-038 | Eager runs other than an ingestion hand-off (OPS-037, D-098), `eval_run`, `model_bakeoff`, `golden_add` with drafting, tier changes and every destructive confirmation are never covered by a standing budget. They always ask when their class is `paid` or `delegated`: step 4 never applies to them, step 5 applies only when the user named the tool in `data.approvals.preapproved_tools`, and never to a destructive confirmation (OPS-034). A local-only bake-off or evaluation run is `cpu-heavy` or `free` and follows step 1 (MOD-188, EVL-170). |
| OPS-039 | Standing budgets and caps are set only in user configuration by a person: through the `config` tool, whose every write a person approves (master section 11), or the CLI. A project file, a per-call parameter and every other tool cannot set them. `data.approvals.preapproved_tools` is stricter: no tool call sets it, the `config` tool included, which returns `CFG_KEY_NOT_WRITABLE` (MST-134). It is changed with the CLI at an interactive terminal or by editing `config.toml`. A standing budget never travels in an export (OPS-105). The one exception is the rename of a corpus, which moves the `<corpus_id>` segment of its budget keys without changing a value (CFG-304). |
| OPS-040 | Spend under a standing budget is reserved and recorded like any other (OPS-058), counts against the corpus and monthly caps, and is marked `approval = standing_budget` in the audit event written when the job is enqueued. When the allowance is used up, the next request asks. |
| OPS-041 | **Delegated items per day.** A day is a UTC calendar day. `standing.delegated_items_per_day` is checked against the row `standing:<corpus_uid>\|<day>` and `budgets.delegated.max_items_per_day` against `all\|<day>`, each by `items_spent + items_reserved + requested items`. Items are reserved and reconciled like money (OPS-058, OPS-059) in `items_reserved` and `items_spent`. A value of 0 means no limit for the machine cap and no allowance for the standing key (section 18). |
| OPS-042 | **Reservation record.** An approval that reserves writes one `budget_reservations` row per `budgets` row it reserved in, in the same registry transaction as the compare-and-set updates (OPS-004). Reconcile (OPS-059) and release read these rows, not the ledger. A job `paused` for `deferred`, `access`, `disk` or `budget` keeps its reservation. A job `paused` for `consent` holds none: it asked before reserving, and an overrun pause keeps what it reserved and adds the difference when approved (OPS-089). A job that reaches a final state releases every row it holds. `doctor` reports a reservation whose job is final or gone (OPS-064). |
| OPS-043 | **Query-time consent.** Two paths exist and no other. (1) A paid step in a query: the caller's choice of `deep`, a per-query budget or answer mode, checked by OPS-061. (2) The conflict judge (`conflicts.detection = llm`, `conflicts.adjudication`, CFL-043): the consent is the corpus's recorded consent, given when a person turns the setting on (`request_consent` with `origin = configure`, COR-063), or for a per-call override to `llm` the confirmation of that call (`origin = judge_call`). At query time the judge makes no `request_consent` call, records no pending approval and enqueues no job; its calls are checked by OPS-061 like any step. Both origins use step 2 and step 6 of section 4 only: no standing budget, no pre-approval and no pending approval covers them, so on a host without elicitation, or after `cancel` or a timeout, nothing is recorded and the caller gets `COR_CONSENT_REQUIRED` (`configure`, API-102) or the abstention with notice `CFL_LLM_CONSENT_NEEDED` (`judge_call`). An approved answer writes `consent.approved`, a refused one `consent.declined`. Turning the setting off ends the consent. A `delegated` judge follows the same path and counts items under OPS-053. |

## 5. Spend ledger and budgets

| ID | Requirement |
|---|---|
| OPS-050 | Every group of LLM calls writes a `spend_ledger` entry: one per job checkpoint per role and model, and one per query per role and model (OPS-062). Fields are those of section 2. `source_kind` is `job` or `query`; the actor is `agent` (name from the handshake, as EVL-002), `session_id`, or `cli` or `system:worker`. No operating-system user or machine name is stored. |
| OPS-051 | `cost_basis` is `actual` when the provider returned token counts, priced with the catalog price in force at the call (`price_as_of` recorded); `estimated` when counts came from the plugin's own estimate, or a batch result arrived before its usage was final. The ledger is append-only: a correction is a new entry with `entry_kind = adjustment` and `adjusts` set to the original, so sums stay exact. |
| OPS-052 | Host-delegated work (D-023) costs session capacity and not money. Its entries have `provider = host_delegated`, `cost_usd = 0`, `items` and the role, and count only against delegated limits (OPS-053). Local-model work writes no ledger entry. |
| OPS-053 | Caps are USD ceilings: `budgets.monthly.cap_usd` over all corpora; `budgets.corpora.<corpus_id>.cap_usd` per corpus, per `month` or `total` (`period`); and `budgets.query.max_usd` and `max_llm_calls` per query. A value of 0 means no cap. `budgets.delegated.max_items_per_day` caps delegated items for the whole machine (0 means none). Consent (section 4) applies whatever the caps. |
| OPS-054 | A price change never rewrites an entry or a reservation. Entries keep the price they were made at. A new request uses the current catalog price (MOD-220); a stale price widens the estimate (MOD-221) and notice `MOD_PRICE_STALE` is not repeated here. A job in flight keeps its approved estimate and is held to OPS-033. |
| OPS-055 | The check for a request of `expected` USD in corpus `C` and month `M` reads the `budgets` rows `all\|M` and `corpus:C\|period` and passes when `spent + reserved + expected` is within the cap of each. |
| OPS-056 | **Soft limit.** A cap is at its soft limit when `spent + reserved >= budgets.soft_pct / 100 x cap` (the same two figures as OPS-055). At `budgets.soft_pct` (80 `[CAL]`) of any cap: spend continues, a standing budget stops covering requests (OPS-037), every request asks, and the notice `OPS_BUDGET_SOFT_LIMIT` (naming the cap, the amount and the headroom) appears once per session per cap. The row's `soft_notified_at` is set when its spend first crosses the limit in the period, and `status` and the spend report show it; it does not limit the notice. |
| OPS-057 | **Hard limit.** A request whose check fails is refused with `OPS_BUDGET_EXCEEDED` (not retryable; hint: raise the cap, or wait for the next period when the cap is monthly). The error names the cap, spent, reserved and requested amounts. A hard limit has no one-off override: the user changes the cap. |
| OPS-058 | **Reservation.** On approval the expected cost is added to `reserved_usd` of every row the check read, by compare-and-set (OPS-004); a failed set repeats the check. A standing-budget request also reserves in `standing:<corpus_uid>\|period`. |
| OPS-059 | **Reconcile.** Each ledger entry adds its amount to `spent_usd` of the month in which the call was made (the month rolls at 00:00 UTC) and subtracts it from `reserved_usd` of the rows its job's `budget_reservations` name (OPS-042). **Month roll:** at its first checkpoint in a new month a running job moves the unspent remainder of each monthly reservation row to the new month's row, in one registry transaction, so the new month's check counts it; a `total` row and a day row are not moved. When the job reaches a final state the rest of its reservation is released from the rows it holds, and any `estimated` entry whose final usage is known gets an adjustment (OPS-051). The run report carries `estimated_usd`, `actual_usd` and `reserved_released_usd`. |
| OPS-060 | At every checkpoint a running paid job checks that no cap is exceeded by `spent` plus the reservations of other jobs. If one is, it pauses with `pause_reason = budget`, writes the notice `OPS_BUDGET_EXCEEDED`, and keeps its checkpoint. |
| OPS-061 | **Per query.** Spec 04's `Budget` for a query is the smaller of the caller's or spec 05's default and the ceilings `budgets.query.max_usd` (0.10 `[CAL]`) and `budgets.query.max_llm_calls` (50 `[CAL]`; the T4 pass uses at most `tiers.t4.pass_test_budget` tests, 50 by default). A budget reduced this way adds the notice `OPS_QUERY_BUDGET_CAPPED`. Before a paid step the worst case is checked against corpus and monthly headroom (OPS-055); if it does not fit, the step is skipped and a `deeper` entry says why (TIR-005). Query spend is checked, not reserved: concurrent queries can overshoot a cap by at most their number times the per-query ceiling. The ceiling covers deeper steps, the LLM shape classifier, the conflict judge and synthesis together (QRY-045). Spec 05 calls this check as `authorize_query_spend(context, corpora, usd)` (QRY-041; OPS-065). A ceiling of 0 means no ceiling and is skipped, never taken as the minimum (OPS-053, TIR-009). |
| OPS-062 | A query writes its entries after the response is built, from the amounts spec 05 reported (OPS-065), with `query_id`, and a write failure never fails or delays the query (as EVL-003). |
| OPS-063 | The spend report (CLI `budget`, and the month figures in `status`) groups the ledger by month, corpus, role, model and job kind, shows `estimated` separately from `actual`, and shows cap, spent, reserved and headroom. A ledger sweep deletes entries older than `budgets.ledger.retention_days` (0 `[CAL]`, keep forever); `budgets` rows are kept, so caps are unaffected. |
| OPS-064 | `doctor` compares each finished job's ledger sum with its run report and each `reserved_usd` with the open reservations of live jobs, and reports a difference (section 14). A difference is reported when it exceeds `budgets.ledger.tolerance_usd` (0.01 `[CAL]`). |
| OPS-065 | **Query-spend interface.** `authorize_query_spend(context, corpora, usd)`: `context` holds `query_id`, `session_id`, `agent`, `step`, `role`, the remaining allowance in USD and calls (QRY-040, QRY-045), and the spend and calls so far; `corpora` is the corpora whose text the step sends; `usd` is the step's worst-case cost, split evenly over `corpora` for the corpus caps and taken whole for the monthly cap. It answers `allowed`, or `refused` with one reason: `query_ceiling`, `query_calls`, `corpus_cap`, `monthly_cap` (the cap named) or `allowance`. A ceiling or cap of 0 is skipped, and an allowance of 0 refuses every paid step (TIR-009). `report_query_spend(query_id, corpus, role, model, usd, tokens, calls)` is called by spec 05 after each step (QRY-042); spec 13 keeps the amounts in memory per `query_id` and writes the ledger entries after the response (OPS-062). A process that exits first loses them. |

## 6. Pending approvals

Spec 02 holds the table (`pending_approvals`, STO-032); master spec MST-131 to MST-134 define when a request becomes one.

| ID | Requirement |
|---|---|
| OPS-080 | A gated action (MST-131) on a host without elicitation records a row (`state = pending`, `tool`, canonical `parameters_json`, `summary`, `requested_by` as `agent:<name>`, `cli`, or `system:<component>` with the component `worker`, `startup`, `escalation` or `refresh`) and returns `approval_id`, `state`, the notice `OPS_APPROVAL_PENDING` and the instruction "ask the user to run `retrellys approve <approval_id>`". It performs no part of the action. An identical pending request (same tool and parameter hash) returns the existing row. |
| OPS-081 | `retrellys approve <id>` approves or denies (`--deny`), and with no id lists pending requests. It requires an interactive terminal on both input and output and refuses otherwise with `OPS_APPROVAL_NEEDS_TERMINAL`. It has no flag, environment variable or file that approves without a person present. No MCP tool approves. Spec 11 gives the syntax. |
| OPS-082 | The screen shows a summary computed afresh at approval time (a dry run of the action, or a new estimate), the stored parameters, and, if the fresh summary differs from the stored one, both. Approval is the person's answer to what is on the screen. |
| OPS-083 | Approval is a compare-and-set `pending` to `approved` (STO-032), then the action runs with exactly the stored parameters in the approving process (enqueueing a job where the action is a job), then `done` or `failed` with `result_json` and `decided_by = cli_approve`. Preconditions are checked again, as CFL-141 does for rulings. An approval is single-use: a later identical call makes a new request. What each kind does at approval, denial, expiry and job cancel is in OPS-089. |
| OPS-084 | A request expires `data.approvals.ttl_hours` (72 `[CAL]`) after `requested_at`. Expiry is computed on read: a request past its `expires_at` is listed as `expired` by every reader. The row is written `expired`, with the audit event `approval.expired`, only by a process that may write: the server at start and once a day in the process holding a lease (with the sweep of OPS-094), `doctor --apply`, and `retrellys approve` when it lists or is asked to decide one. A read-only `status` call (the session-start hook) does not sweep; it lists a request past `expires_at` as `expired` and writes nothing. Approving an expired request returns `OPS_APPROVAL_EXPIRED`. |
| OPS-085 | An MCP client (an agent) sees only its own requests through `status` (section 14): id, tool, summary, state and, once decided, a short result. A repeat of the original call while `pending` returns the same id. It cannot approve, read parameters it did not send, or change a request. The CLI at a terminal sees every request. The session-start hook is the plugin's own caller, not an agent: it lists every pending request of a corpus its profile can see (PLG-141), and requests that name no corpus. |
| OPS-086 | Rows in a decided state are deleted after `data.jobs.retention_days`. Every state change writes an audit event (OPS-090). A corpus deletion marks that corpus's pending requests `failed` with `corpus_deleted`, and the jobs waiting on them are cancelled with it (COR-041). |
| OPS-087 | `data.approvals.preapproved_tools` (default empty) lists tools that act without approval for unattended use (MST-134). It is read from user configuration only. Each pre-approved call writes an audit event with `approval = preconfigured`, and `status` shows a notice while the list is non-empty. An entry for `config`, `ruling_save` or `ruling_revoke` is ignored: a person confirms every `config` write (CFG-204) and every ruling (CFL-140). A pre-approval never covers a destructive action (MST-134, D-054): an entry naming a tool whose only gated actions are destructive is ignored, and for a tool with both kinds it covers only the others. A pre-approval never covers the cloud permission, an export that includes flagged originals, or an export of text in which the rescan found secrets (MST-134, SEC-198). On POSIX, when `config.toml` is writable by group or others, the list is ignored for that run (SEC-192). |
| OPS-088 | A request has a `kind`: `tool_call` (a gated action; the default), `consent` (a `paid` or `delegated` job waiting `paused`, or a job asking again after an overrun, section 4 step 7 and OPS-033), `cloud_permission` (spec 15 section 9.2, step 7) or `download` (a model download, MOD-180 and MOD-186; it stores the model, revision and size, and its screen is MOD-180's prompt). A `cloud_permission` request stores the corpus, the operation and the provider, and its screen is spec 15's prompt (section 9.3). For it, `retrellys approve <id>` records `allow` and `--deny` records `local_only`, both through spec 07's `set_cloud_permission`; what happens to the job is in OPS-089. It is never satisfied by a pre-approval, a standing budget or a per-query budget (SEC-198). In a session whose host supports elicitation, repeating the original call or resuming the paused job (`job_cancel` with `resume`) asks the question again through spec 15's prompt. `status` lists these requests with the others (OPS-223). |
| OPS-089 | **Entry and exit of every approval wait.** A job waiting for an approval is `paused` with `pause_reason = consent`, a `wait_for` (`cost`, `overrun`, `cloud_permission` or `download`) and the `approval_id` of its request. The table below gives the job's state after each outcome. `resume` never makes such a job `queued`: only an approval does (OPS-017). Approval is a compare-and-set (OPS-083); a `consent` approval first re-checks the cloud permission and the budget (section 4, steps 2 and 3) on a fresh estimate, then reserves (OPS-058, OPS-042), writes the decision event and sets `consent_ref`, clears `wait_for` and `approval_id`, and sets the job `queued`. If the job is no longer `paused`, the request becomes `failed` with `job_gone`. Cancelling a job whose request is `pending` sets the request `failed` with `job_cancelled`. Every outcome writes the audit events of section 7. |

| Request `kind` (`wait_for`) | Approve | Deny | Expire |
|---|---|---|---|
| `tool_call` (no job) | The action runs with the stored parameters; a job it enqueues starts `queued` with its `consent_ref`; the request ends `done` or `failed` | `denied`; nothing runs | `expired`; nothing runs |
| `consent` (`cost`) | As in OPS-089; request `done` with the `job_id`. If the re-check fails the request is `failed` with the error code and the job stays `paused` with `pause_reason = budget`, or `wait_for = cloud_permission` with a new request when the permission is no longer `allow` | `denied`; the job is `cancelled` with reason `consent_declined`, nothing reserved | `expired`; the job stays `paused`, `approval_id` cleared, `wait_for` kept; `resume` asks again |
| `consent` (`overrun`) | As above, reserving only the added amount; the job continues from its checkpoint | `denied`; the job is `cancelled` with reason `consent_declined`, committed units kept, reservation released | As `cost` |
| `cloud_permission` | `allow` recorded; the job goes on to step 3 of section 4: `queued` when a standing budget or pre-approval covers it, else a new `consent` request (`wait_for = cost`) and the job stays `paused` | `local_only` recorded; the job is `cancelled` with reason `cloud_local_only` | As `cost` |
| `download` | Spec 09 downloads the model (MOD-180). When the hash check passes, every job waiting for that model is `queued`; a failed download leaves the request `failed` and the jobs `paused` with `error_code` set | `denied` (`MOD_DOWNLOAD_DECLINED`); each job waiting for that model is `cancelled` with reason `download_declined`, committed units kept | As `cost` |

## 7. Audit trail

The audit trail records administrative actions and who did them (D-040). It is separate from the query log (spec 14): different file, content and retention.

| Group | Actions recorded (`action` value) |
|---|---|
| Corpus | `corpus.create`, `corpus.configure` (COR-065), `corpus.rename` (with each `access.corpora` and `budgets.corpora` key moved, CFG-304), `corpus.relocate`, `corpus.delete`, `corpus.register`, `link.apply` (COR-233), `link.unlink`, `link.exclude`, `link.dismiss` (COR-232, COR-322), `profile.change` (PLG-267), `access.override` (COR-304) |
| Content | `ingest.start`, `sync.start` (root names and kinds, never paths), `document.remove`, `originals.purge`, `originals.restore`, `reprocess.start` |
| Index and tier | `tier.set`, `tier.pin`, `asset.drop` (TIR-274), `model.assign`, `embedder.swap` (with `approval = in_advance` when `models.embed.backfill = upgrade`, MOD-158), `model.download` |
| Rulings | `ruling.save`, `ruling.revoke` (CFL-144) |
| Consent and budgets | `consent.approved`, `consent.declined`, `consent.deferred`, `approval.requested`, `approval.approved`, `approval.denied`, `approval.expired`, `config.write` for keys under `budgets` and for `privacy`, `access` and `data.approvals` |
| Data movement | `export.create`, `import.create`, `snapshot.create`, `snapshot.delete`, `snapshot.restore` |
| Maintenance | `job.cancel`, `job.pause`, `job.resume`, `doctor.repair`, `clean.apply`, `querylog.purge` (EVL-011), `system.migrate`, `system.upgrade` |
| Configuration | `config.write` for every other key written through the `config` tool or the CLI |

| ID | Requirement |
|---|---|
| OPS-090 | Every action in the table writes one `audit_events` row. `outcome` is `ok`, `failed`, `refused` or `declined`. A refused or failed administrative action is recorded too. `ingest.start` and `sync.start` record the job, not each document; per-document history is the ledger of spec 01. |
| OPS-091 | `actor_kind` is `agent` (the MCP client; `actor` is `agent:<name>` from the handshake), `user_cli` (`actor` is `cli`), or `system` (`actor` is `system:<component>` with the component `worker`, `startup`, `escalation` or `refresh`, as in OPS-080). `session_id` is the server or CLI process's `ses_` identifier. When an approval was needed, `proposer` is the actor that asked, and `approval` is `host` (elicitation), `cli_approve` (`retrellys approve`), `cli_terminal` (a CLI command confirmed at the terminal, SEC-197), `standing_budget`, `preconfigured`, `in_advance` or `none`, with `approval_id` where one exists. No operating-system user name or machine name is recorded. |
| OPS-092 | `detail` holds identifiers, counts, sizes, enum values and, for configuration writes, the key and the old and new values each cut to 200 characters `[CAL]` (COR-065). The value of a credential key is never stored, only that the key changed. The trail holds no query text, no document text, no quote, no file system path and no secret. |
| OPS-093 | The row is written in the same registry transaction as the registry change it reports where there is one; otherwise immediately after the action. A write failure is retried 3 times `[CAL]` and then logged at error; it never fails the action, except a consent decision (OPS-033). |
| OPS-094 | The trail is append-only: the repository offers insert, read, and one retention delete by date. Rows older than `data.audit.retention_days` (730 `[CAL]`; 0 keeps all) are deleted by a sweep at server start and once a day in the process holding a lease. It is not exported, not snapshotted, and survives corpus deletion. It is a record for the user, not protection from a hostile local user (master section 1.2). |
| OPS-095 | It is read with CLI `audit` (filters: time, action, corpus, actor, outcome; paged) and nowhere else. `status` shows only the time of the last event and the count within the status window (`data.jobs.status_window_h`). No MCP tool returns events. |
| OPS-096 | `corpus.delete` records the corpus's final index epoch, so an import or restore of the same `corpus_uid` can set a higher one (OPS-139). |
| OPS-097 | **Emitters.** The owner of an action calls the audit writer (this file, OPS-093) when it acts: spec 03's handlers for `ingest.start`, `sync.start`, `document.remove` and `reprocess.start`; spec 07 for the Corpus group and `profile.change` (PLG-267); spec 06 for `tier.set` and `tier.pin`; spec 04 for `asset.drop` (`drop_asset`, TIR-274); spec 09 for `model.assign`, `model.download` and `embedder.swap`; spec 14 for `querylog.purge`; this file for the rest. `datahome.delete` is not an event: the trail is deleted with the data home (OPS-263). A test per action name calls it and finds one row. |

## 8. The export bundle

An export is a portable copy of one corpus for moving or sharing (research 04, section 10.2). A snapshot (section 10) is the local safety copy; an export is the file that leaves the machine. The bundle is one file `<corpus_id>.ragpack`, a zip (zip64 allowed), read with no extra dependency.

| Member | Content |
|---|---|
| `manifest.json` | Section below |
| `corpus.db` | A transactionally consistent copy from `copy_consistent` (STO-300), vectors in its `embeddings` table, with the exclusions below |
| `originals/<aa>/<sha256>` | Stored originals, only on request |
| `figures/<aa>/<sha256>` | Figure crops referenced by the copy's `figures` rows (small, always included) |
| `evals/<run_id>.json`, `.md` | Evaluation reports, only on request |
| `querylog.jsonl` | Query-log rows, only on request |

**Manifest fields.** `format` (`retrellys-bundle`) and `format_version` (1); `plugin_version`; `schema_version` and `min_compatible_version` of `corpus.db`; `created_at`; `corpus_uid`, `corpus_id`, `description`; `tier` label; `index_epoch` at copy time (informational); `sizing_tokenizer` (name, file hash) and `chunker` (name, version); `parsers` (name to version); `embedding` (the fields of MOD-240 for each space: fingerprint, provider kind, model id, revision or file hashes, dimensions, quantization, prefixes, pooling, normalize, input limit, `db_dtype`, state); `counts` (sources, versions by status, chunks, indexed chunks, artifacts by kind, originals included and omitted with bytes, figure crops, golden queries, corpus-scope rulings); `includes` (the flags below as booleans); `omitted` (what was left out and how many); `members` (path, bytes, SHA-256, kind).

| What | Default | Rule |
|---|---|---|
| Database, chunks, provenance, version ledger (spec 01), origin records, extracted text (masked, MST-124), keyword index, graph, derived artifacts, corpus card, tier and switches | Included | Always |
| Embeddings (vector rows) | Included | `include_vectors = false` drops them and the `embedding_spaces` rows; import then re-embeds (OPS-135) |
| Corpus-scope rulings | Included | Travel with the corpus (CFL-137); `include_rulings = false` omits them |
| Golden queries and entries | Included | EVL-015; `include_golden = false` omits them |
| Stored originals | Not included | `include_originals`. The manifest and result state how many objects and bytes were left out |
| Originals flagged as holding a secret | Not included | Only with `include_originals` and `include_flagged_originals`, when `privacy.export.flagged_originals` is `ask`, and after a person's confirmation in the OPS-034 form. Spec 15 owns the policy (SEC-102); this file provides the mechanism: `list_originals(exclude_secret)` (STO-142) |
| Evaluation reports | Not included | `include_evaluation_reports` (EVL-015) |
| Query log | Not included | `include_query_log`: only rows whose searched corpora are all this corpus, agent fields removed, text masked (EVL-014, EVL-018), and the manifest says it was included |

| ID | Requirement |
|---|---|
| OPS-100 | `export_corpus` is a durable job of the corpus. Its cost class is `free`, or `cpu-heavy` when the estimate exceeds 5 minutes `[CAL]`; the estimate is the bytes from `disk_usage` divided by 50 MB/s `[CAL]`, and is returned before work starts. It needs `read` access (COR-300). A dry run returns the manifest preview, the size estimate and the `omitted` list, and writes nothing. |
| OPS-101 | Steps: (1) check options, access, and free space at the destination of at least 1.1 times the estimate `[CAL]`, else `OPS_NO_SPACE`; (2) `copy_consistent` into `tmp/` with `empty_tables` for the tables in OPS-103 and `reset_runtime_state`; (3) edit the copy: delete the machine-local settings of OPS-104, run `incremental_vacuum`; (4) write `<dest>.partial`, hashing each member as it is written (originals and crops stored uncompressed, other members deflated); (5) write the manifest; (6) reopen the file and check every hash and the manifest counts against the copy (`data.export.verify`, true); (7) rename to the final name; (8) write the audit event with the bundle's SHA-256 and the `includes` flags, and show that hash to the user. A failure removes `<dest>.partial` and `tmp/` files. The bundle, snapshot and temporary files are created through `private_dir` and `private_file` (SEC-220). |
| OPS-102 | An existing destination is refused with `OPS_DEST_EXISTS` unless `overwrite` is set. A source object gone by copy time is counted in `omitted` and warned in the run report (STO-300). |
| OPS-103 | The tables emptied in the copy are those that hold runtime or machine-local state: `jobs`, `job_checkpoints`, `run_reports`, `dead_letters`, `work_items`, `pair_verdicts`, `conflict_observations`, `eval_records`, and the query-time LLM cache if a table exists (TIR-276). A job from one machine therefore never runs on another, and no consent travels. |
| OPS-104 | Machine-local or consent-bearing settings are deleted from the copy's `corpus_settings`: `ingest.sources`, `ingest.watch.*`, `ingest.schedule.*`, `ingest.refresh.*`, `ingest.parsers.*`, `models.*`, `evaluation.shadow.*`, `conflicts.detection` when `llm`, and `conflicts.adjudication`. Other keys travel (tier, switches, processing toggles, the corpus settings `store_originals` (key `ingest.originals.store`) and `history_searchable` (keys `ingest.history.searchable`, `ingest.history.retention_versions`, `ingest.history.retention_days`), authority rules, scope rules, golden settings). |
| OPS-105 | The bundle never holds: provider credentials or references; `config.toml`; any registry row (profiles, groups, user rulings, `cloud_permission`, access rules, budgets, spend ledger, audit, approvals, snapshots); worker lease state; the query log unless asked; vector files and approximate indexes (they are rebuilt, STO-284); model weights; migration backups; paths of the exporting machine other than those in origin records, which are provenance (DAT-030). |
| OPS-107 | **Export gate.** Between steps 3 and 4 of OPS-101 the job calls spec 15's `export_gate(corpus, options)` on the copy (SEC-290). The gate rescans the copy's text, applies the flagged-original policy and masks credentials in stored URLs. `SEC_EXPORT_SECRETS_FOUND` and `SEC_EXPORT_FLAGGED_DENIED` fail the job and remove its temporary files. The two confirmations (flagged originals, SEC-102; `acknowledge_secrets_in_text`, SEC-291) are asked when the tool is called, before the job is enqueued; without the confirmation the call returns `OPS_FLAGGED_NOT_CONFIRMED`. The gate's decision and the facts of SEC-103 go into the audit event, the manifest and the result. |
| OPS-106 | The result lists what was included, what was left out and why, the bundle size and its SHA-256. Origin records keep their original paths, which may name the exporter's user directory: the result says so when `fs_path` values are present, and offers `redact_origin_paths` (default false), which nulls `fs_path`, `fs_relative_path`, `os_download_url` and `os_referrer_url` in the copy. |

## 9. Import

`import_corpus` turns a bundle into a registered corpus. It is a transient job (section 3) up to registration; the jobs it leaves behind are durable jobs of the new corpus. It needs `write_content` on an existing target (COR-300 table) and no other approval, except `on_exists = replace` (OPS-034).

**Steps, in order.** The requirements below name them.

1. Check options, access, and free space for extraction (at least 1.2 times the bundle size `[CAL]`, else `OPS_NO_SPACE`).
2. Extract into `<data home>/tmp/import-<id>/` and validate (OPS-130). `inspect_only` ends here and reports the manifest summary, the verdicts and what would be reset.
3. Check versions and identity (OPS-131, OPS-132). For `replace`: the confirmation (OPS-034) and the automatic snapshot `before_import_replace` (OPS-133). Nothing outside `tmp/` has been written before this step ends.
4. Machine-local reset (OPS-134).
5. Migrate `corpus.db` if older (OPS-131), then `check_corpus` at the level `check` names.
6. Set the epoch (OPS-139) and decide the embedding and tokenizer notices (OPS-135, OPS-136).
7. Register (OPS-140); for `replace`, the directory switch of OPS-168 in place of a new directory.
8. Enqueue the rebuilds (OPS-137) and return the result.

| ID | Requirement |
|---|---|
| OPS-130 | **Validate before writing.** `inspect_only` (and every import, in step 2) checks: the file is a zip; `manifest.json` parses and `format` and `format_version` are known; every member's size and SHA-256 equal the manifest while it is extracted to `<data home>/tmp/import-<id>/`; `corpus.db` has our `application_id` (STO-250), passes `PRAGMA quick_check` (`integrity_check` with `check = full`), and its `corpus_meta` `corpus_uid` equals the manifest; manifest counts equal `corpus_counts` of the copy; each original and crop file hashes to its name. A failure is `OPS_BUNDLE_INVALID` or, for a hash mismatch, `OPS_BUNDLE_CORRUPT`; nothing is registered and `tmp/` is cleaned. |
| OPS-131 | **Versions.** A bundle whose `plugin_version` has a newer major version than the installed plugin, or whose `schema_version` is above the highest migration the code knows, is refused with `OPS_BUNDLE_NEWER` (MST-122, STO-257; hint: update the plugin). A bundle of an older major or minor version imports when migrations lead from its `schema_version`, and `corpus.db` is migrated at step 5 (STO-253); if no path exists, `OPS_BUNDLE_OLD` names the version. |
| OPS-132 | **Existing identity.** If `corpus_uid` is registered here, the default is `OPS_CORPUS_EXISTS` (hint: use `on_exists = replace`, restore a snapshot, or delete the corpus first). A `corpus_id` taken by another corpus, or held as an alias (COR-031), is refused as `COR_ID_EXISTS` unless `as_id` gives a free one. A bundle cannot be imported twice side by side, because `corpus_uid` is part of every identifier (master section 5). |
| OPS-133 | **Replace.** `on_exists = replace` needs the confirmation of OPS-034 showing what is lost (sizes, counts, snapshots kept), takes an automatic snapshot of the existing corpus (`before_import_replace`), and then uses the switch of OPS-168 instead of a new directory. The bundle's settings replace the existing corpus's, except the keys of OPS-104, which keep their live values (as OPS-163 does for restore). `cloud_permission`, subscriptions and access rules are in the registry and are kept. |
| OPS-134 | **Machine-local reset.** After extraction the import deletes again the keys of OPS-104 and empties the tables of OPS-103 (a hand-made bundle may carry them) and sets `cloud_permission = unset` for a corpus the import creates; an import with `on_exists = replace` keeps the stored value (OPS-133, COR-064, COR-012). It adds the notice `OPS_IMPORT_SETTINGS_RESET` listing the reset key groups. Source roots must be declared again with `ingest`; the notice says so. The `root_identities` table is kept, so a root declared again under its old name keeps its case rule and every identifier (ING-019, D-077). Corpus-scope rulings in the bundle (CFL-137) become active only after one confirmation of the whole set, which shows their count (D-090); declining imports the corpus without them, and the `inspect_only` report shows the count. The confirmation is never covered by a pre-approval (MST-134). |
| OPS-135 | **Embeddings.** For each space in the manifest the import checks whether a model with that fingerprint can run here (spec 09). `embedding = auto` (default) keeps the space when it can. When the model is not installed, the corpus is lexical-only for queries (MST-102), the notice `OPS_IMPORT_MODEL_MISSING` names the model, its download size and the choices, and nothing is downloaded: a download is its own approval (MOD-180). `embedding = reembed` starts spec 09's embedder switch to this machine's pick (MOD-152 steps 2 to 5, with their own estimate and approval), keeping the imported space `active` until the swap and `retired` after it. A bundle without vectors (`include_vectors = false`) has no space and takes the same switch. |
| OPS-136 | **Tokenizer.** The corpus keeps its `sizing_tokenizer` (COR-003). If its file is not present here, the notice `OPS_IMPORT_TOKENIZER_MISSING` says that new documents cannot be chunked until it is: ingestion into the corpus refuses with `ING_TOKENIZER_MISSING` and never substitutes another counter (spec 03, section 11). |
| OPS-137 | **Rebuilt after import**, as free or `cpu-heavy` jobs of the new corpus with their estimate: the vector file of each non-retired space (`rebuild_vector_file`; until it exists, search scans SQLite rows, STO-125); `rebuild_keyword_index` only if `check_corpus` finds the keyword row count differs from indexed chunks (STO-281). Not shipped and not rebuilt unless offered: approximate indexes (STO-130), pair verdicts, caches, link suggestions. Ordinary processes re-derive the in-memory graph view from the graph generation. |
| OPS-138 | Import starts no `paid` or `delegated` job and enqueues nothing that needs consent. Stale or missing derived artifacts are found afterwards by the usual rules (spec 01, section 9; spec 04 lazy promotion). Imported `eval` and query-log content is absent unless `import_query_log` is set; imported rows are marked `origin = imported` and never count as live history (EVL-005). |
| OPS-139 | **Epoch (STO-150).** The imported database's `index_epoch.epoch` is set to one more than the highest of: the bundle's value, the existing corpus's value (replace), and the final epoch of any `corpus.delete` audit event for this `corpus_uid` (OPS-096), so a result cache entry made on this machine for the same `corpus_uid` can never match. |
| OPS-140 | **Registration** (step 7) is the last step that changes the registry: create `corpora/<corpus_id>/` from the extracted files (a rename within the volume where possible), then the registry row (STO-017, STO-013 path check), then apply `subscriptions.auto_subscribe_new` as `corpus_create` does (COR-010). A crash earlier leaves a `tmp/import-*` directory that `collect_orphans` removes. The result lists what was imported, reset and rebuilt, the notices above, and the next steps. An audit event `import.create` records the counts and the manifest's bundle hash. |

## 10. Snapshots and restore

A snapshot is a named point-in-time copy of one corpus, kept on this machine in `<data home>/snapshots/<corpus_uid>/<snapshot_id>/` (spec 02, section 2).

| Part | Content |
|---|---|
| `corpus.db` | A `copy_consistent` copy with `reset_runtime_state`, and `empty_tables` for the tables of OPS-103. All `corpus_settings` are kept, because the copy stays on this machine |
| `originals/`, `figures/` | Objects hard-linked from the live store, or copied when linking is impossible. `include_originals = false` leaves them out |
| `manifest.json` | `snapshot_id`, `name`, `reason`, `plugin_version`, `schema_version`, `index_epoch`, counts, SHA-256 of `corpus.db` |
| Not held | Vector files and approximate indexes (rebuilt), registry rows, the query log, jobs, the audit trail |

**Automatic snapshots** (`kind = auto`) are taken by `request_auto_snapshot(corpus, reason)`, which risky operations of other specs call before they act.

| Reason | Taken before | Delivered with |
|---|---|---|
| `before_restore` | A restore (OPS-160) | M1 |
| `before_import_replace` | An import with `on_exists = replace` (OPS-133) | M1 |
| `before_bulk_removal` | A `document_remove` selecting more than `data.snapshots.bulk_removal_pct` (25 `[CAL]`) of active sources | M1 |
| `before_reprocess` | A sync with `reprocess` over at least `data.snapshots.reprocess_min_docs` (100 `[CAL]`) documents, since new chunk identifiers stale or tombstone derived artifacts (ING-208) | M1 |
| `before_drop_asset` | `drop_asset` or a tier change that drops an asset holding paid artifacts (TIR-274) | M4 |

| ID | Requirement |
|---|---|
| OPS-150 | `snapshot` with `action = create` takes a snapshot with a `name` (slug form of master section 5, unique per corpus; default `snap-<YYYYMMDD-HHMM>`), an optional `note` and `include_originals` (default true). Automatic names are `auto-<reason>-<YYYYMMDD-HHMM>` with underscores as hyphens. A bad or taken name is `OPS_SNAPSHOT_NAME_INVALID`. |
| OPS-151 | A snapshot needs free space of at least 1.2 times the database size `[CAL]` (as STO-253), plus the bytes of the originals and crops when hard links are not possible (a test link in `tmp/` fails, so every object is copied), else `OPS_NO_SPACE`. It is a durable job of the corpus: `free`, or `cpu-heavy` when estimated above 5 minutes `[CAL]` (database bytes at 50 MB/s `[CAL]`). It blocks no process (STO-300). The catalogue row is written `state = building` first and `complete` last. A crash leaves a `building` row that `doctor` removes with its directory. |
| OPS-152 | `snapshot` with `action = list` returns, per snapshot: name, id, kind, reason, time, index epoch, `size_bytes`, `exclusive_bytes` (bytes whose link count is 1, so freed if it is deleted) and `pinned`, plus the corpus total. It also lists the pre-migration copies in `migrations-backup/` as `kind = migration` (restorable, section 15, OPS-157). |
| OPS-153 | Retention. Manual snapshots stay until deleted. Automatic ones are deleted when more than `data.snapshots.auto_keep` (3 `[CAL]`) exist for the corpus (oldest first) or one is older than `data.snapshots.auto_retention_days` (30 `[CAL]`), unless `pinned` (`action = pin`). A sweep runs with the audit sweep (OPS-094). `action = delete` removes a snapshot and its directory. |
| OPS-154 | Size reporting: `status` and `corpus_info` show per corpus the snapshot count and `exclusive_bytes` total; when the total over all corpora exceeds `data.snapshots.warn_bytes` (10 GiB `[CAL]`) `status` carries `OPS_SNAPSHOT_SPACE` naming the largest. Because originals are hard-linked, an originals purge frees disk only for objects no snapshot links (OPS-194). |
| OPS-155 | A snapshot taken automatically adds the notice `OPS_SNAPSHOT_TAKEN` to the result of the operation that caused it, with the name. The operation waits for the snapshot; if it fails, the operation does not run (`OPS_NO_SPACE` or the failure), except that the user may re-issue it with `snapshot_before = false` on the CLI. |
| OPS-156 | **`request_auto_snapshot(corpus, reason)`** is called by the owner of the risky operation before it acts: spec 03 for `before_bulk_removal` (`document_remove`) and `before_reprocess` (a sync with `reprocess`); spec 06 for `before_drop_asset` (`drop_asset`, or a tier change that drops an asset with paid artifacts); this file for `before_restore` and `before_import_replace`. It returns the snapshot name, or `skipped` when the reason is not in `data.snapshots.auto`, or the error that stops the operation (OPS-155). The caller makes the size test of the reasons table (percentage or document count) before calling. |
| OPS-157 | **Restoring a migration copy.** The pre-migration copy of STO-253 is a copy of `corpus.db` only. Its listed id is `mg_` plus its file name, and its record is read from the file (`schema_version`, `index_epoch`, size). It has no manifest, SHA-256 or originals. Restore (OPS-161) skips the checksum and uses `check_corpus(quick)` instead; originals and crops are linked from the live store, and a version whose original is not there is set `purged` as step 5 says. |
| OPS-160 | **Restore** (`snapshot` with `action = restore`, approval each call, OPS-034 form) is a transient job that replaces the live corpus with the snapshot. The confirmation shows what is lost: documents, chunks, artifacts, golden queries, and rulings added since the snapshot. |
| OPS-161 | Steps: (1) approval; (2) check `write_content`, the snapshot's `schema_version` (newer than the code is `OPS_SNAPSHOT_INCOMPATIBLE`), and free space; (3) take `before_restore`; (4) take the worker lease with `yield` (STO-191), waiting up to 60 s `[CAL]`, else `COR_CORPUS_BUSY` (retryable), and set the corpus's queued and paused jobs `cancelled` with reason `restored`; (5) build `corpora/<corpus_id>.r<n>/`: copy `corpus.db` after checking its SHA-256, link or copy originals and crops (an original missing from the snapshot is linked from the live store when present, else its version is set `purged` with an `original_purged` event); (6) migrate if older (STO-253); (7) apply OPS-163; (8) `check_corpus(quick)`; (9) in one registry transaction `set_corpus_path` to the new directory; then, as the last write to the old database, raise its epoch with the reason `relocated` (STO-155); then release the lease; (10) delete the old directory (retrying locked files, STO-116; a leftover is collected later); (11) enqueue vector-file rebuilds; (12) audit. Step 9 is the only visible switch, so a failure before it leaves the corpus as it was. |
| OPS-162 | Other processes learn of the switch at their next query, through STO-155: the write of step 9 raises the old database's epoch with the reason `relocated`, and a process that sees it re-reads the registry row and reopens at the new path. A query running during the switch finishes on the old files. |
| OPS-163 | The restored database keeps the snapshot's settings except the consent-bearing keys of OPS-104 (`conflicts.detection` when `llm`, `conflicts.adjudication`, `evaluation.shadow.allow_paid`), which keep their live values. Its index epoch is one more than the higher of the snapshot's and the live corpus's (STO-150). `cloud_permission` and subscriptions are in the registry and do not change. Before the switch, the restored or imported (`replace`, OPS-168) database's `corpus_meta.lease_generation` is set to the restoring process's own lease generation (STO-197), so a restored file never lowers the corpus fence. |
| OPS-164 | What restore does to **jobs**: the restored corpus has none (OPS-103), live jobs were cancelled, and the job history and run reports of the replaced database are not kept; the audit trail records the restore. **Vector files:** none are carried; rebuild jobs are enqueued and, until each ends, search scans SQLite rows (STO-125). **Caches:** result and query-time caches are keyed on the new, higher epoch and never match; process-held state is dropped by the epoch check (STO-153). **Derived artifacts** are as of the snapshot. |
| OPS-165 | A snapshot of a corpus that has since been deleted does not exist: deleting a corpus deletes its snapshots (OPS-260). No snapshot is taken before a deletion; the confirmation (COR-040) says so and recommends an export. |
| OPS-168 | For import `replace`, OPS-161 step 4 (take the corpus's lease and cancel its queued and paused jobs) and steps 9 and 10 (the directory switch and removal of the old directory) apply, with the extracted bundle as the source in place of a snapshot. Import's own steps 4 to 6 and 8 replace OPS-161 steps 5 to 8 and 11, with OPS-139 setting the epoch. The imported database's `corpus_meta.lease_generation` is set as OPS-163 says (STO-197). |

## 11. Near-duplicate report

CLI `duplicates` starts a transient job, kind `neardup_report`, over one corpus or a named set of corpora. It only reports. It deletes, removes and merges nothing; its suggestions are text. It reuses spec 08's definition of a near-duplicate (CFL-010): normalized text identical, or word 5-shingle Jaccard at least `conflicts.duplicate_jaccard` (0.85 `[CAL]`), or containment at least `conflicts.duplicate_containment` (0.90 `[CAL]`).

Method, no model and no network:

1. **Exact.** Group current source versions (across the chosen corpora) by `content_sha256`. Groups of two or more are `exact` clusters.
2. **Shared chunks.** Build an inverted index from `chunks.text_sha256` to sources over indexed chunks. For each pair of sources sharing a hash compute Jaccard and containment over their sets of distinct chunk hashes. A hash shared by more than 50 sources `[CAL]` is boilerplate: it makes no pairs and is counted in the summary as `boilerplate_chunks`. Pairs at or above the thresholds are `chunk_overlap` edges. This reads hashes only.
3. **Shingle data.** For each source not already in a cluster, normalize its extracted text (CFL-010), take word 5-shingles, hash each to 64 bits, and keep per source: `shingle_count` (the number of distinct shingle hashes); a MinHash signature of 128 values `[CAL]` from fixed seeds, so signatures compare across corpora; and the **sample**, the distinct shingle hashes whose value modulo 16 is 0 (1 in 16 `[CAL]`).
4. **Candidates.** Two ways, either makes a pair a candidate. (a) Banding for similar documents: cut each signature into 16 bands of 8 rows `[CAL]`; two sources sharing a whole band are candidates. (b) Sampling for a short document inside a long one, which banding misses because their Jaccard is low: an inverted index from sample hash to sources (a hash held by more than 50 sources `[CAL]` is skipped, as in step 2); two sources are candidates when each has at least 200 distinct shingles `[CAL]` (about 12 sample hashes) and they share at least 3 sample hashes `[CAL]` and at least half of the smaller source's sample `[CAL]`. A source with fewer than 200 shingles can still be an `exact` or banding match but is not tested for containment.
5. **Verify.** Verification is exact and reads only candidate pairs: re-read both texts, build their sets of distinct shingle hashes (an in-memory cache of 64 sets `[CAL]` keeps a long document that many short ones sit in), and compute Jaccard and containment of the smaller set in the larger, `|A ∩ B| / min(|A|, |B|)` as CFL-010 states it. Pairs at or above the thresholds are `shingle` edges. The signature is used only to find candidates.
6. **Cluster.** Join edges into connected components. For each cluster record the kind of its weakest edge.
7. **Suggest.** Order members by authority rank, then earliest confident effective date, then earliest `first_seen_at`, and mark the first as `suggested_keep`. This follows CFL-011 except its third key: CFL-011 uses retrieval rank, which a report has none of, so `first_seen_at` takes its place.

| ID | Requirement |
|---|---|
| OPS-180 | The report holds, per cluster: `cluster_id`, `kind` (`exact`, `chunk_overlap`, `shingle`), members (`corpus`, `source_id`, address with version pin, title, `size_bytes`, `authority_class`, document date, `first_seen_at`, chunk count), the similarity figures of each edge, `suggested_keep`, and the bytes and chunks that would be saved by dropping all but one. The summary has counts of clusters and members, total duplicate bytes and chunks, per corpus and across corpora. It holds no document text. |
| OPS-181 | Within one corpus is the default; across corpora needs an explicit `corpora` list, each readable by the caller (COR-300), and the report names each member's corpus. Steps 1 and 2 are `free` and read the databases read-only. Steps 3 to 5 read extracted text (step 5 reads it again for candidate pairs only); the job's cost class is `cpu-heavy` when the estimate (extracted bytes at 5 MB/s `[CAL]`) exceeds 5 minutes `[CAL]`, with the estimate shown first (section 4). |
| OPS-182 | The report is limited to `data.neardup.max_clusters` (500 `[CAL]`), largest saving first, with the true totals stated. It is read through `job_status` with `detail = full` or written to a local file named by the caller. It is not stored in a database and not exported. |
| OPS-183 | The job writes an audit event only when a file is written, and never changes a corpus. A later action on a cluster is the user's own call of `document_remove`. |

## 12. Purging originals

Decision D-016. Spec 01 (DAT-055) defines the effect; spec 02 provides `purge_originals(content_hashes)` (STO-143). `originals_purge` needs approval on every call (master section 11) and `write_content` (COR-300).

**Selection.** Every call takes `corpus` and exactly one primary selector, and any filters.

| Option | Selects |
|---|---|
| `scope = not_current` (default) | Originals of versions whose status is `superseded` or `removed` |
| `scope = all` | The above and originals of `current` versions. Needs `include_current = true` |
| `source_ids`, `uri_prefix`, `path_glob`, `tag`, `format` | Versions of the named sources (as `document_remove`, ING section 18) |
| Filters `older_than` (date of `ingested_at`), `larger_than` (bytes), `has_secret` (flagged originals only), `require_recoverable` | Narrow any of the above |
| `target_bytes` | Select until at least that many bytes would be freed, in this order: non-current before current, then recoverable before not, then largest first |

An original is **recoverable** when its origin record gives a way back: the file is still at `fs_path` with equal size and mtime (`live_file`), the source is a fetched URL (`url`), or it is a clean git file (`vcs_dirty` false, commit known; `git_clean`). Otherwise `none`.

| ID | Requirement |
|---|---|
| OPS-190 | `dry_run` defaults to true. A dry run changes nothing and returns: versions and distinct objects selected; bytes that would be freed; bytes held by snapshots (OPS-194); counts by status, format and recoverable class; versions kept because an object is shared (OPS-191); flagged originals; and the oldest and newest `ingested_at`. The approval screen shows this summary. |
| OPS-191 | Selection resolves to content hashes, because an object is shared by every version with identical bytes (DAT-051). A hash is purged only when every version using it is selected; otherwise it is skipped and counted `shared_kept`. |
| OPS-192 | The run is a durable job (`free`). It calls `purge_originals` in batches of 500 hashes `[CAL]`, one checkpoint per batch. It keeps origin records, extracted text, chunks, placements, citations and `content_sha256` (DAT-038, DAT-055); a verification result is unchanged (DAT-056). An object that cannot be moved aside keeps its row and is counted as failed; one moved aside whose deletion after the commit fails waits in the corpus's `tmp/` for `recover_moved` (STO-143) and is counted as pending deletion (storage's `moved_pending()`, STO-143). The run report gives `bytes_freed` (which counts an object only once its file is deleted), objects purged, objects failed, `objects_pending_deletion`, and an `original_purged` ledger event per version (spec 01). |
| OPS-193 | After a purge, `open_source` with `want = original_path` returns `DAT_ORIGINAL_UNAVAILABLE` with the origin hints (spec 01, section 11.2), `corpus_info` shows the new counts (DAT-057), and `status` drops the large-store notice if the size falls below the threshold. A sync does not store the original of a version whose `original_state` is `purged` again; DAT-053 applies only to `not_stored` (open point 7). `also_disable_storing = true` sets `ingest.originals.store` false for the corpus in the same call (a settings write, audited). |
| OPS-194 | Originals hard-linked into a snapshot (OPS-150) stay on disk after a purge until the snapshot goes. The dry run and report show `held_by_snapshots` bytes and name the snapshots. |
| OPS-195 | The purge writes an audit event `originals.purge` with the selector kind, counts and bytes, and no paths. |
| OPS-196 | **Restoring an original** (the action of DAT-222) is CLI `originals restore`, not a tool. It takes a corpus and a source version (an address with pin, or `source_id` for the current version) and an optional `to`. It requires `original_state = stored`; the default target is the origin record's `fs_path`, used only when `acquired_on_host` is this host, else `to` is required. It refuses a target inside the data home, refuses an existing file unless `--overwrite` (an existing file with the same hash is reported `already_present` and left), asks for confirmation on a terminal, writes to a temporary name and renames, creates missing parent directories, and sets the file's modification time to the recorded `source_mtime_ns`, so a later check sees size and mtime equal and finds the file unchanged. It changes no database row and writes an audit event `originals.restore` with the result and no path. |

## 13. Disk usage

| ID | Requirement |
|---|---|
| OPS-210 | `status` (brief) shows per visible corpus its total bytes (the sum of the categories of `disk_usage`, STO-301), stored-original bytes, and snapshot `exclusive_bytes`. `detail = full` adds every `disk_usage` category (database split, WAL, vector files per fingerprint with state, approximate indexes, originals stored once and logical, purged and never-stored counts, figure crops, evals, tmp, migration backups, reclaimable) and the data home's free space. |
| OPS-211 | A store is **large**, and `status` raises the notice `OPS_STORE_LARGE` once per session, when stored originals exceed `ingest.originals.warn_bytes` (10 GiB `[CAL]`, DAT-058), or a corpus's total exceeds `data.disk.corpus_warn_bytes` (20 GiB `[CAL]`; at 1M chunks the database is about 4 to 6 GB and the vector file about 1.5 GB, spec 02, section 19). The notice names the corpus, its size, and the largest reclaimable categories with the action for each: purge originals, remove a retired index (OPS-261), delete snapshots, run `clean`. Nothing is removed automatically. |
| OPS-212 | `OPS_DISK_LOW` is raised when free space on the data home's volume is below `data.disk.min_free_bytes` (5 GiB `[CAL]`). Operations that copy or build (export, import, snapshot, vector rebuild, migration) check their own need first (OPS-101, OPS-151, STO-253). |
| OPS-213 | `disk_usage` is computed on request and cached for `data.disk.cache_s` (300 `[CAL]`) per corpus; a brief `status` never walks directories. |

## 14. `status` and `doctor`

**`status`** (query toolset, no approval) answers in one call: is the system healthy, what is running, and what needs the user. It makes no model call, hashes no file, uses no network and takes no lock. It reads the registry, `corpus_counts` (STO-302), `index_epoch`, job counts and cached figures. It writes nothing: it does not sweep expired approvals, and one past its expiry is listed as `expired` (OPS-084).

| Section (brief) | Content |
|---|---|
| `version` | Plugin version, registry and corpus schema state; `pending_migrations` count and `OPS_MIGRATION_PENDING` when a corpus needs migrating (OPS-250); a corpus opened read-only for a newer schema (STO-252) |
| `corpora` | Per visible corpus: `corpus_id`, state, tier label, sources, indexed chunks, vector coverage share (STO-105), index epoch, sizes (OPS-210), `read_only` |
| `work` | The worker summary of OPS-011, `running`, `queued`, `paused` counts by reason, jobs failed within the status window (`data.jobs.status_window_h`), dead letters open |
| `approvals` | Pending requests (at most 5 `[CAL]`: id, kind, tool, summary, expiry; OPS-088) and decided ones within the status window with their result. An MCP client sees its own requests only; the CLI at a terminal and the session-start hook (the plugin's own caller, not an agent, PLG-141) see every request of the corpora they can see (OPS-085) |
| `budgets` | Month spent, reserved and cap; per corpus where capped; soft or hard state (section 5) |
| `sources` | `staleness_check` counts per corpus (ING-311), computed at most once per `data.status.check_ttl_s` (300 `[CAL]`) per corpus and process, with the age of the figures |
| `notices` | `OPS_STORE_LARGE`, `OPS_DISK_LOW`, `OPS_SNAPSHOT_SPACE`, `OPS_BUDGET_SOFT_LIMIT`, `STO_NO_WORKER`, `STO_VECTOR_DELTA_LARGE`, a pending-approvals count, `OPS_QUERY_LOG_OFF`, the open link-suggestion count (spec 07), and the list of pre-approved tools when non-empty |

| ID | Requirement |
|---|---|
| OPS-220 | The brief form is at most 800 tokens `[CAL]` for 10 corpora and answers within 500 ms `[CAL]` on the reference laptop, when cached figures exist. `detail = full` adds OPS-210 and the per-model state. |
| OPS-221 | When `evaluation.log.enabled` is false, `status` carries `OPS_QUERY_LOG_OFF`: queries are not logged, so escalation has no history and `feedback` is unavailable (EVL-007). |
| OPS-222 | `status` lists only corpora the caller may see and counts only those (COR-300). Budget and spend figures are machine totals and do not name a hidden corpus. |
| OPS-223 | The session-start hook (spec 11) calls `status` brief, read-only, and shows the notices and every pending approval of the corpora its profile can see to the user and agent (OPS-085, PLG-141). |
| OPS-224 | `status` also lists pending tier recommendations per corpus (spec 06, ESC-111): the recommendation's identifier, target tier, kind and age. The hook shows them with the pending approvals. |
| OPS-225 | The brief `status` result has the sections of the table above, each present when its owner is in the build and a corpus is visible, with these fields: `version`, `corpora`, `work`, `approvals`, `budgets`, `sources`, `notices`. A test builds a registry with one corpus, one running job, one pending approval and a pending migration, and finds each; the corpus that needs migrating is unchanged byte for byte afterwards (OPS-250). `status` makes no model call, hashes no file, uses no network and takes no lock; a test counts them. When `config.toml` or a restrictive value cannot be read, `status` and `doctor` show `CFG_FILE_INVALID` or `CFG_KEY_IGNORED` with the held keys and the actions blocked, never their values (CFG-119); `doctor` runs without a data home when CFG-113 applies. |
| OPS-226 | `doctor` exits 0 when its worst finding is `ok` or `info`, 6 for `warn` and 7 for `error` (PLG-301). The exit status of a run with `--apply` is that of the findings after the repairs. |
| OPS-227 | A `doctor` finding has `severity`, `code`, a message, and `repair` (an action id or none) with its cost class. `doctor` without `--apply` changes nothing, and with `--apply` runs no `paid` or `delegated` repair. |

**`doctor`** (CLI) checks the installation and, with `--apply`, repairs what it can. `--report` writes the redacted diagnostic report of SEC-232 (PLG-264). The default is a dry run (MST-014 spirit; STO-280 to STO-284 take `dry_run`). A finding has `severity` (`ok`, `info`, `warn`, `error`), `code`, a message, and `repair` (an action id, or none) with its cost class. The exit status reflects the worst severity. `doctor` runs no `paid` or `delegated` action.

| Check | Uses | Repair offered with `--apply` |
|---|---|---|
| Data home and registry | `check_data_home` (STO-280); SQLite version (STO-002); Python 3.12 or 3.13 (MST-051); path safety (STO-013) | `rediscover_corpora` for unregistered directories; remove `*.tmp`, never a corpus's `tmp/purge-*` file, which waits for `recover_moved` under the lease (STO-143, STO-280) |
| Each corpus | `check_corpus(quick)`; `full` with `--full` (a job when estimated above 5 minutes `[CAL]`) | `rebuild_keyword_index`, `rebuild_vector_file`, `rebuild_derived`, `collect_orphans(apply)` (STO-282, STO-284). Base-table damage: report only and offer a snapshot restore (STO-286) |
| Worker lease and jobs | Holder, heartbeat age, jobs `running` or `queued` with no holder, crash-looped jobs (`STO_JOB_CRASH_LOOP`), jobs paused for an expired approval or for budget | None. States the command (`retrellys worker`) and `job_cancel` or `resume` |
| Models and providers | For each assigned role: weights present and size equal to the catalog; each corpus's embedder runnable (OPS-135); sizing tokenizer present; each configured provider answers a no-cost listing call and its credential resolves (never printed), skipped with `--offline` | None. Names the download or assignment step. Spec 09 supplies the checks |
| Configuration | `config.toml` and the project file parse and validate (spec 12); keys naming a missing corpus (COR-032); `data.approvals.preapproved_tools` non-empty; budget coherence (soft below cap, standing budget kinds known) | Rewrite stale corpus keys (with confirmation) |
| Registry housekeeping | Expired approvals; `snapshots` rows without directories and directories without rows; `building` snapshots; ledger against run reports and reservations (OPS-064); finished jobs past retention | Expire approvals; remove orphan rows and directories; `purge_finished_jobs` |
| Disk | Free space (OPS-212); store sizes (OPS-211); `reclaimable` | None. Lists `clean` targets |
| Security | Spec 15's `check_permissions` on the data home, `config.toml`, the databases and each corpus directory: file modes, and on Windows the principals with access (SEC-220 to SEC-222); a secret in the project file (COR-093); with `--full`, a re-hash of every cached weight file (SEC-122) | Set the modes of files and directories the plugin created (SEC-222). A changed weight file is reported, never repaired |
| Upgrade | Pending migrations; leftover migration backups past `data.migrations.keep_backups` | Remove surplus backups |

| ID | Requirement |
|---|---|
| OPS-230 | A repair is an operation of spec 02 or a registry change named in the table, runs only under `--apply`, writes an audit event `doctor.repair` with the check code and counts, and is a job when it can exceed a few seconds. |
| OPS-231 | `doctor` never invents or edits data in a base table (STO-286) and never deletes a corpus directory, original, ledger event, origin record or extracted text. |
| OPS-232 | A missing optional capability (a model, an extra, a provider) is reported as a finding with the install or setup step, never as a crash (MST-102). |

## 15. Upgrades

| ID | Requirement |
|---|---|
| OPS-250 | When the plugin version changes, the registry is migrated first (STO-253, copy in `backups/`). A corpus is migrated at its first write-open, or before its first read by the read path of STO-253 (spec 02, section 14), by the process that opens it. A report-only read never migrates: `status`, the session-start hook through it, and `doctor` without `--apply` read only the corpus's `application_id` and `user_version`, take no lock, and report an older corpus as pending with the registry's figures (spec 02, section 14). Until then `status` shows `pending_migrations` and the notice `OPS_MIGRATION_PENDING`; after it, the notice `OPS_MIGRATED` once per session names the corpus and the versions. Each migration writes an audit event `system.migrate` with versions, duration, and the backup kept; a migration made while the registry is read-only (STO-034) writes it at the next open with a writable registry: that open compares each corpus's `schema_migrations` rows (`version`, `applied_at`, `app_version`) with the `system.migrate` events already in the audit trail, and writes one event, marked `deferred`, per migration not yet recorded. Test: migrate a corpus under a read-only registry, reopen the registry writable, and find exactly one `system.migrate` event for it; a second reopen adds none. A change of plugin version writes `system.upgrade` and sets `registry_meta.last_plugin_version`. |
| OPS-251 | The pre-migration copy of STO-253 is the snapshot taken before an upgrade; spec 13 takes none beyond it. It stays for `data.migrations.keep_backups` copies and is listed by `snapshot list` as `kind = migration`. A migration that rebuilds an index does so as a job and says that lexical search is unavailable until it ends (STO-255). |
| OPS-252 | **Downgrade.** An older plugin on a newer database opens it read-only with `STO_SCHEMA_NEWER_READONLY` when `min_compatible_version` allows, and `status` says which operations are blocked (ingest, jobs, settings, import, restore). Otherwise the corpus is refused with `STO_SCHEMA_TOO_NEW`. The way back to an older plugin is: install it, restore the `migration` snapshot made before the upgrade (changes since are lost), and the user is told that before approving. A newer registry blocks the whole plugin with the same two codes. A bundle or snapshot newer than the code is refused (OPS-131, OPS-161). |

## 16. Removing data

| ID | Requirement |
|---|---|
| OPS-260 | **Deleting a corpus** follows COR-041 to COR-043. Spec 07 calls `before_delete(corpus)`, which: deletes every snapshot directory and row of the corpus; marks its pending approvals `failed` (OPS-086); removes `budgets.corpora.<corpus_id>` keys; and writes `corpus.delete` with the corpus's final epoch, sizes and counts. Its `detail` also carries the counts of what COR-042 removes afterwards: profile entries and `exclude` entries, the default-set entry, the dissolved group, `access.corpora` and `budgets.corpora` keys, `link_suggestions` rows, and the query-log rows purged (spec 07 passes them to the writer when the removal is done). The spend ledger, audit trail, budget rows and bundles at user-chosen paths remain. COR-030 and COR-042 add the `budgets.corpora.<id>` keys to the keys they rewrite or remove (open point 3). |
| OPS-261 | **Retired indexes and old vector generations.** A retired embedding space's size is reported by `status` full and `corpus_info` (MOD-152). CLI `clean --retired-index <corpus>` removes it with `delete_space` (STO-107): it shows the size, states that rollback to the old embedder is then impossible without a rebuild, and asks for confirmation. Old vector generations are removed by `collect_orphans` (STO-116, STO-282); on Windows a generation another process maps stays and is retried. |
| OPS-262 | **`clean`** (CLI, dry run by default, `--apply`) offers these targets, each stating the bytes freed and what is left behind: `tmp` and orphans (`collect_orphans`); `jobs` (`purge_finished_jobs`); `llm-cache` (the query-time cache of TIR-276; recomputed on demand at query cost); `report-cache` (community reports, TIR-234; these are paid artifacts, so the target shows the estimated cost to regenerate and asks for confirmation); `plugin-cache` (STO-019; recreated at download or compute time); `models` (weights assigned to no role; a later use needs a new approved download, MOD-180); `snapshots` (as `snapshot delete`); `retired-index` (OPS-261). Result caches need no clearing: they are keyed on the index epoch. Each applied target writes `clean.apply`. |
| OPS-263 | **Uninstalling.** The host removes the plugin and its cache directory; the data home stays (D-025). CLI `uninstall-data` (name for spec 11) deletes the data home only after listing what it will remove (size by category, corpora with size, snapshots, models) and what it leaves, and a typed confirmation. It refuses while any worker lease is held. It deletes corpora through the corpus delete path (STO-017), then snapshots, models, logs, backups, tmp, cache, `registry.db`, and last `config.toml`. It leaves: registered external corpus directories (it unregisters them), bundles and files at user-chosen paths, project files, credentials held outside the data home (environment variables, the operating-system credential store), and the host's own plugin data. It writes no audit event, because the trail is deleted with the rest. |
| OPS-264 | Deletion of any kind lists what it leaves behind in its result. No deletion is silent. |

## 17. Tools

Spec 10 turns these into schemas. Errors carry `code`, `message`, `retryable`, `hint` (MST-100).

**`status`** (query toolset, no approval). Inputs: `detail` (`brief` default, `full`), `corpus` (optional filter), `check_sources` (default true; the staleness figures are cached, section 14). Output: the sections of section 14. Errors: none for a normal call; `STO_REGISTRY_READONLY` does not fail it.

**`job_status`** (query, no approval). Inputs: `job_id` (optional), `corpus`, `state`, `kind`, `limit`, `cursor`, `detail`. Output: OPS-010 to OPS-013. Errors: `OPS_JOB_NOT_FOUND`.

**`job_cancel`** (admin, no approval). Inputs: `job_id`, `action` (`cancel`, `pause`, `resume`), `reason`. Output: `job_id`, `state`, `control`, and for a resume that needs consent the outcome of OPS-017 (`state = queued`, or `approval_id` with the notice `OPS_APPROVAL_PENDING`). Errors: `OPS_JOB_NOT_FOUND`, `OPS_JOB_FINAL`, `OPS_CONSENT_DECLINED`, `MOD_DOWNLOAD_DECLINED`, `OPS_RESUME_BLOCKED`, `OPS_BUDGET_EXCEEDED`, `COR_CORPUS_READ_ONLY`.

**`export_corpus`** (admin, no approval; flagged originals and secrets found in text confirm, OPS-107; `overwrite` of an existing bundle confirms as a destructive action, OPS-034, D-055). Inputs: `corpus`, `dest`, `include_originals`, `include_flagged_originals`, `acknowledge_secrets_in_text`, `include_rulings`, `include_golden`, `include_vectors`, `include_query_log`, `include_evaluation_reports`, `redact_origin_paths`, `overwrite`, `dry_run`. Output: `job_id`, or the dry-run preview (OPS-100); on completion the OPS-106 result. Errors: `COR_CORPUS_NOT_FOUND`, `OPS_DEST_EXISTS`, `OPS_NO_SPACE`, `OPS_FLAGGED_NOT_CONFIRMED`, `OPS_CONSENT_DECLINED`, and spec 15's `SEC_EXPORT_FLAGGED_DENIED` and `SEC_EXPORT_SECRETS_FOUND`. A read-only corpus can be exported.

**`import_corpus`** (admin, no approval; `replace` confirms, OPS-034; a bundle that holds rulings confirms them as one set, D-090). Inputs: `bundle`, `as_id`, `on_exists` (`refuse` default, `replace`), `embedding` (`auto` default, `reembed`), `check` (`quick` default, `full`), `import_query_log`, `inspect_only`. Output: `job_id`, or the inspection (manifest summary, verdicts, what would be reset). Errors: `OPS_BUNDLE_INVALID`, `OPS_BUNDLE_CORRUPT`, `OPS_BUNDLE_NEWER`, `OPS_BUNDLE_OLD`, `OPS_CORPUS_EXISTS`, `COR_ID_EXISTS`, `COR_ID_INVALID` (an `as_id` not of the slug form or reserved, COR-014), `OPS_NO_SPACE`, `OPS_CONSENT_DECLINED`, `COR_CORPUS_READ_ONLY`.

**`snapshot`** (admin, no approval; `restore` and `delete` approve each call, OPS-034, D-055). Inputs: `action` (`create`, `list`, `delete`, `pin`, `unpin`, `restore`), `corpus`, `name`, `note`, `include_originals`. Output: a snapshot record or list (OPS-152), or `job_id` for `create` and `restore`. Errors: `OPS_SNAPSHOT_NOT_FOUND`, `OPS_SNAPSHOT_NAME_INVALID`, `OPS_SNAPSHOT_INCOMPATIBLE`, `OPS_NO_SPACE`, `COR_CORPUS_BUSY`, `OPS_CONSENT_DECLINED`, `COR_CORPUS_READ_ONLY`.

**`originals_purge`** (admin, approval each call). Inputs: the selection of section 12, `dry_run` (default true), `also_disable_storing`. Output: the dry-run summary (OPS-190), or `job_id` and then the OPS-192 report. Errors: `OPS_SELECTOR_INVALID`, `OPS_SELECTION_EMPTY`, `OPS_PURGE_CURRENT_NEEDS_FLAG`, `OPS_CONSENT_DECLINED`, `COR_CORPUS_READ_ONLY`, `COR_CORPUS_NOT_FOUND`.

### 17.1 Error and notice codes

| Code | Kind | Retryable | Raised when |
|---|---|---|---|
| `OPS_JOB_NOT_FOUND`, `OPS_JOB_FINAL`, `OPS_RESUME_BLOCKED` | error | no | OPS-014, OPS-015, OPS-017 |
| `OPS_CONSENT_REQUIRED` | error | no | A `paid` or `delegated` job is enqueued or claimed without a `consent_ref` (OPS-030). A resume that needs consent returns an outcome instead (OPS-017) |
| `OPS_CONSENT_DECLINED` | error | no | The user declined (section 4). A tool with its own code, such as `EVL_CONSENT_DECLINED`, returns that instead |
| `OPS_BUDGET_EXCEEDED` | error, notice | no | Hard limit (OPS-057, OPS-060). Raised for `model_bakeoff`, `eval_run`, `golden_add` and any paid job |
| `OPS_APPROVAL_NOT_FOUND`, `OPS_APPROVAL_EXPIRED`, `OPS_APPROVAL_NEEDS_TERMINAL` | error | no | OPS-081, OPS-084 |
| `OPS_BUNDLE_INVALID`, `OPS_BUNDLE_CORRUPT`, `OPS_BUNDLE_NEWER`, `OPS_BUNDLE_OLD`, `OPS_CORPUS_EXISTS`, `OPS_DEST_EXISTS`, `OPS_FLAGGED_NOT_CONFIRMED` | error | no | Sections 8 and 9 |
| `OPS_NO_SPACE` | error | yes | OPS-101, OPS-151 |
| `OPS_SNAPSHOT_NOT_FOUND`, `OPS_SNAPSHOT_NAME_INVALID`, `OPS_SNAPSHOT_INCOMPATIBLE` | error | no | Section 10 |
| `OPS_SELECTOR_INVALID`, `OPS_SELECTION_EMPTY`, `OPS_PURGE_CURRENT_NEEDS_FLAG` | error | no | Section 12 |
| `OPS_APPROVAL_PENDING`, `OPS_BUDGET_SOFT_LIMIT`, `OPS_QUERY_BUDGET_CAPPED`, `OPS_STORE_LARGE`, `OPS_DISK_LOW`, `OPS_SNAPSHOT_TAKEN`, `OPS_SNAPSHOT_SPACE`, `OPS_MIGRATION_PENDING`, `OPS_MIGRATED`, `OPS_QUERY_LOG_OFF`, `OPS_IMPORT_MODEL_MISSING`, `OPS_IMPORT_TOKENIZER_MISSING`, `OPS_IMPORT_SETTINGS_RESET` | notice | n/a | Once per session each (MST-083) |

## 18. Configuration keys

Spec 12 compiles these. `budgets.*` and `data.approvals.preapproved_tools` are user-level only (OPS-039). Keys with `<corpus_id>` are machine-local and follow a rename (COR-030).

| Key | Type | Default | Meaning |
|---|---|---|---|
| `budgets.monthly.cap_usd` | number | 0 (none) | Monthly cap over all corpora (OPS-053) |
| `budgets.ledger.tolerance_usd` | number | 0.01 `[CAL]` | Largest ledger-versus-run-report difference `doctor` accepts (OPS-064). |
| `budgets.corpora.<corpus_id>.cap_usd` | number | 0 (none) | Corpus cap |
| `budgets.corpora.<corpus_id>.period` | enum | `month` | `month` or `total` |
| `budgets.corpora.<corpus_id>.standing.kinds` | list | empty | Job kinds covered (OPS-037) |
| `budgets.corpora.<corpus_id>.standing.usd_per_period` | number | 0 | Allowance per period |
| `budgets.corpora.<corpus_id>.standing.max_job_usd` | number | 0 | Largest single job |
| `budgets.corpora.<corpus_id>.standing.delegated_items_per_day` | int | 0 | Delegated items allowed per day |
| `budgets.corpora.<corpus_id>.standing.expires` | date | none | End of the standing budget |
| `budgets.query.max_usd` | number | 0.10 `[CAL]` | Per-query ceiling (OPS-061) |
| `budgets.query.max_llm_calls` | int | 50 `[CAL]` | Per-query call ceiling |
| `budgets.soft_pct` | int | 80 `[CAL]` | Soft limit as a share of a cap |
| `budgets.consent.overrun_factor` | number | 1.2 `[CAL]` | OPS-033 |
| `budgets.consent.cpu_heavy_ask_minutes` | int | 30 `[CAL]` | Estimate above which a `cpu-heavy` job asks first; `0` never asks (section 4 step 1, D-092) |
| `budgets.delegated.max_items_per_day` | int | 0 (none) | Machine-wide delegated cap |
| `budgets.ledger.retention_days` | int | 0 (forever) | OPS-063 |
| `data.approvals.ttl_hours` | int | 72 `[CAL]` | Pending-approval lifetime |
| `data.approvals.preapproved_tools` | list | empty | MST-134, OPS-087 |
| `data.audit.retention_days` | int | 730 `[CAL]` | OPS-094; 0 keeps all |
| `data.jobs.status_window_h` | int | 24 `[CAL]` | Finished jobs shown by `job_status` |
| `data.snapshots.auto_keep` | int | 3 `[CAL]` | Automatic snapshots kept per corpus |
| `data.snapshots.auto_retention_days` | int | 30 `[CAL]` | Age limit of automatic snapshots |
| `data.snapshots.warn_bytes` | int | 10737418240 `[CAL]` | Snapshot size that raises the notice |
| `data.snapshots.auto` | list | all reasons of section 10 | Reasons that take an automatic snapshot |
| `data.snapshots.bulk_removal_pct` | int | 25 `[CAL]` | `before_bulk_removal` (section 10) |
| `data.snapshots.reprocess_min_docs` | int | 100 `[CAL]` | `before_reprocess` |
| `data.export.verify` | bool | true | Re-read and re-hash after writing (OPS-101) |
| `data.disk.corpus_warn_bytes` | int | 21474836480 `[CAL]` | Corpus size that raises `OPS_STORE_LARGE` |
| `data.disk.min_free_bytes` | int | 5368709120 `[CAL]` | Free space that raises `OPS_DISK_LOW` |
| `data.disk.cache_s` | int | 300 `[CAL]` | Age of cached `disk_usage` |
| `data.neardup.max_clusters` | int | 500 `[CAL]` | OPS-182 |
| `data.status.check_ttl_s` | int | 300 `[CAL]` | Age of cached staleness figures |

Existing keys used: `data.jobs.retention_days`, `data.migrations.keep_backups`, `ingest.originals.warn_bytes`, `conflicts.duplicate_jaccard`, `conflicts.duplicate_containment`, `models.embed.backfill`, `models.bakeoff.overrun_factor`, `evaluation.log.enabled`, `subscriptions.auto_subscribe_new`.

## 19. Milestones (D-041)

Each part goes in the earliest milestone that needs it.

| Milestone | Delivered | Why then |
|---|---|---|
| M0 | Nothing user-visible. Storage supplies the primitives (spec 02, section 21) | |
| M1 | Jobs for the user (`job_status`, `job_cancel`, OPS-010 to OPS-018); consent procedure for `free`, `cpu-heavy` and destructive confirmations (steps 1, 6, 7; OPS-034, OPS-035); pending approvals of kinds `tool_call` and `download` and `retrellys approve` (section 6; OPS-089 rows for those kinds); the origin and mode table (OPS-020); `request_auto_snapshot` (OPS-156); audit trail (section 7); `status` and `doctor` contents (OPS-225 to OPS-227); `status` and `doctor`; export, import (without the embedder switch), snapshots and restore with the M1 automatic reasons; originals purge and restore; disk-usage reporting; upgrades; `clean` and data removal; `before_delete` | `corpus_delete`, `document_remove`, `corpus_configure` and the first embedding job exist in the first usable release and need approval, audit, status and a way to move and recover data. Originals exist from M1 (D-016) |
| M2 | The near-duplicate report | It needs spec 08's duplicate thresholds (CFL-010), which arrive with conflict resolution |
| M3 | Import with `embedding = reembed` (OPS-135), the retired-index removal (OPS-261) and recommendations in `status` (OPS-224, ESC-111) | The first two need the embedder switch and `retired` spaces (MOD-152, STO-124) |
| M4 | Spend ledger, caps, soft and hard limits, reservation and its record (OPS-041, OPS-042), per-query ceiling and its interface (OPS-065), standing budgets, paid and delegated consent (steps 2 to 5), the query-time consent paths (OPS-043), the approval kinds `consent` and `cloud_permission` (OPS-088, OPS-089; spec 15's flow is M4), `before_drop_asset` | The first paid operations ship with the API providers and host-delegated work (spec 09, M4): paid bake-off runs, lazy `prefix` jobs, LLM-drafted golden queries |
| M5 to M7 | No new parts. Each tier's jobs use the consent procedure and budgets as they stand | |
| Not planned | A corpus-wide conflict audit job (OPS-280) | Spec 08, open point 2 |

| ID | Requirement |
|---|---|
| OPS-280 | A corpus-wide conflict audit job is a later addition. It is in no milestone M0 to M7 and no first release. When added, it is a job that goes through the consent procedure like any other, with an estimate. |
| OPS-281 | Before M4, no `paid` or `delegated` operation exists, so steps 2 to 5 of section 4 and the ledger are not built. A `paid` job enqueued before they exist is refused (OPS-030). |

## 20. Needs placed on this file

| Need | From | Met by |
|---|---|---|
| `originals_purge` selection options; the action that restores an original to its old path | Spec 01, open point 2; DAT-222 | OPS-190 to OPS-196, section 12 |
| Content of `audit_events`, `spend_ledger`, `budgets`, `snapshots` | Spec 02, section 3 | Section 2, OPS-004 |
| `doctor`, snapshots and export built on storage's primitives, not respecified | Spec 02, sections 16 and 17 | Section 14 table (`check_data_home`, `check_corpus`, `collect_orphans`, rebuilds), OPS-101 and OPS-151 (`copy_consistent`), OPS-210 (`disk_usage`), OPS-192 (`purge_originals`), OPS-261 (`delete_space`), OPS-262 (`purge_finished_jobs`) |
| Restore and import pass the old epoch so the new one is higher | Spec 02, STO-150 | OPS-139, OPS-163 |
| `job_status` shows lease holder and heartbeat age, and says when no worker exists | Spec 02, STO-194 | OPS-010, OPS-011 |
| Standing budget per corpus for lazy index work | Spec 04, TIR-121 | OPS-036 to OPS-040 |
| Per-query budget for paid steps | Spec 04, TIR-005 | OPS-061 |
| A corpus-wide conflict audit job is a later addition | Spec 08, open point 2 | OPS-280, section 19 |
| Corpus-scope rulings travel with an export; user rulings and conflict observations do not | Spec 08, section 9 (CFL-137) | Section 8 table, OPS-103, OPS-105 |
| Size of a retired index reported and removed on request; embedder swap approved in advance recorded in the audit trail | Spec 09, MOD-152, MOD-158 | OPS-210, OPS-261; section 7 (`embedder.swap`, OPS-091) |
| Budget errors for `model_bakeoff` and other paid runs | Spec 09, sections 14 and 17 | OPS-057, OPS-060, section 17.1 |
| `status` says when the query log is off | Spec 14, EVL-007 | OPS-221 |
| A log purge writes an audit entry; export leaves the query log out unless asked and carries golden queries by default; paid evaluation runs obey budgets and consent | Spec 14, EVL-011, EVL-014, EVL-015, EVL-170 | Section 7 (`querylog.purge`), section 8 table, OPS-030, OPS-038, OPS-057 |
| Include and exclude mechanism for originals flagged as holding a secret | Master spec, MST-125 | Section 8 table (`include_flagged_originals`, OPS-034 form), OPS-107; policy is SEC-102 |
| Restore and import `replace` set the corpus fence to the restorer's generation | Spec 02, STO-197 | OPS-163, OPS-168 |

## Open points

1. **Spec 15 policy for flagged originals.** Settled by SEC-102: exporting flagged originals needs `include_flagged_originals`, the user setting `privacy.export.flagged_originals = ask`, and a person's confirmation that no pre-approval or budget replaces (OPS-034). Spec 15's export gate runs inside the job (OPS-107), and a pending approval may be of kind `cloud_permission` (OPS-088).
2. **Requests to spec 02.** Settled: relocation is signalled through the epoch (STO-155), `pause_reason` has the value `budget`, and a `<corpus_id>.r<n>` directory is legal (STO-016).
3. **Requests to spec 07.** Settled: COR-030 and COR-042 rewrite and remove the `budgets.corpora.<corpus_id>` keys, and COR-040 says deletion removes snapshots and takes none first.
4. **Relocated folder corpora.** Settled: a folder or file source is now identified by its root's name and its path relative to the root (ING-011), so identifiers survive a move or an import on another machine, and a root's path can be changed without changing them (ING-014).
5. **Missing sizing tokenizer.** Settled: ingestion refuses with `ING_TOKENIZER_MISSING` and never substitutes another counter (spec 03, section 11).
6. **Imported query-log rows.** Settled: they are marked `origin = imported` (EVL-005).
7. **Sync and purged originals.** Settled: DAT-053 says a sync never stores a purged original again.
8. **Embedder replacement when the old model is missing.** Settled: MOD-159 lets the user download the model or approve a replacement without the comparison.
9. **No tools for some operations.** Settled by D-071: these stay CLI-only, with `eval fetch` (D-074).
10. **Unmeasured figures.** The 50 MB/s export and snapshot rate, the 5 MB/s near-duplicate rate, and the 800-token and 500 ms `status` targets are estimates until the M1 benchmarks run (STO-340 applies). Hard-link behaviour of snapshots on Windows and on file systems without links, and the speed of `copy_consistent` on a multi-gigabyte corpus, were not measured.
11. **Cancel of a provider batch.** Settled: spec 09 provides `cancel_batch` (MOD-194).
12. **Imported rulings and D-021.** Settled by D-090: one confirmation of the whole set at import (OPS-134).
13. **What a denial or an expiry does to a waiting job (OPS-089).** Settled by D-058: a denial cancels the job (committed units kept, nothing reserved); an expiry leaves it `paused` and `resume` asks again.
