# Kickoff: finish the specification

Use this prompt to resume the RetrellysRAG specification in a new session. It
records what is done, what remains, the rules that have worked, and the brief for
each file still to write.

## Resume here

Last updated 2026-11-15, after specs 10 and 15 landed. Work paused there on the
owner's instruction; no further agent was started and none is running. Fifteen
of seventeen files exist; specs 11, 12 and 16 remain.

1. Read `CLAUDE.md`, `docs/README.md`, `docs/specs/README.md` and the end of
   `docs/decisions/decision-log.md`. Run `git status` and `git log --oneline -10`.
2. Specs 10 and 15 are drafted and committed; no agent is running.
3. Settle the open points of specs 10 and 15. Their rows in the state table
   summarise what each agent reported; the files' "Open points" sections have
   the detail. Mark spec 13 open point 1 settled by SEC-102. Add the owner
   questions they raise (spec 15 open points 1 and 2; spec 10's departures from
   D-038 on approval for deleting tools) to the list below. Commit.
4. Dispatch spec 12 (needs 15) and spec 11 (needs 10), two at a time at most.
5. Dispatch spec 16 last; it maps every requirement to a milestone.
6. Run the review pass at the end of this file, then present the owner
   questions below with the specification.

## How to work

- **Two agents at a time at most.** `spec-writer` runs on Sonnet at high effort.
  Use Opus for spec 10, which needs exactness.
- **Commit a draft as soon as it lands**, with this file's state table updated
  and the draft's unsettled open points listed in it. Only then settle the open
  points across the other specs, as a separate commit. A usage limit can stop
  the session at any moment.
- **Settling open points.** A missing shared definition (identifier, term,
  role, vocabulary, configuration root) goes into the master spec. Never let two
  specs define the same thing. When a draft needs something from another spec,
  edit that spec and mark the open point "Settled" with the requirement that
  settles it. A point that needs the owner's decision goes into "Questions for
  the project owner" below, and the draft keeps it open.
- **After a usage limit.** An agent that was stopped can be resumed with a
  message and keeps its context. An agent can also hang through a limit without
  a failure notice and still show as running. If one has written no file 30
  minutes after the limit reset and has not answered a message, stop it and
  dispatch again.
- **Mechanical check**, after every round of edits (PowerShell, from the
  repository root). It must report no duplicates and no undefined references:

```powershell
$defs = @{}; $dupes = @()
foreach ($f in Get-ChildItem docs/specs/[0-9]*.md) {
  Select-String -Path $f.FullName -Pattern '^\|\s*([A-Z]{3}-\d{3})\s*\|' | ForEach-Object {
    $id = $_.Matches[0].Groups[1].Value; if ($defs.ContainsKey($id)) { $dupes += $id }; $defs[$id] = $f.Name } }
$missing = foreach ($f in Get-ChildItem docs/specs/[0-9]*.md) {
  Select-String -Path $f.FullName -Pattern '\b(MST|DAT|STO|ING|TIR|QRY|ESC|COR|CFL|MOD|API|PLG|CFG|OPS|EVL|SEC|RDM)-\d{3}\b' -AllMatches |
    ForEach-Object { foreach ($m in $_.Matches) { if (-not $defs.ContainsKey($m.Value)) { "$($f.Name):$($_.LineNumber) $($m.Value)" } } } }
"Defined: $($defs.Count); duplicates: $($dupes -join ', '); undefined: $(@($missing).Count)"; $missing
```

  On 2026-11-15, with 15 specs drafted, it reported 1,492 IDs, no duplicates
  and one undefined reference: spec 15 line 36 cites `SEC-037`, which spec 15
  does not define. Fix it in step 3.

## State

| File | State | Still owed |
|---|---|---|
| `00-master-spec.md` | Written; extended by each draft: identifiers (`approval_id`, `holder_id`, `golden_id`, `run_id`, `bakeoff_id`, `session_id`, `snapshot_id`, `recommendation_id`), the `query_assist` role, the terms graph generation and trial, MST-089 (`answer` object), MST-094 (transient job), root descriptions. | Reviewer pass |
| `01-data-model-and-provenance.md` | Drafted and revised. `parse_status` gains `no_text`; DAT-147 allows a short-lived orphaned vector; propagation step 8 states the cache rule; no `community` artifact kind; effect of turning `history_searchable` off; a sync never re-stores a purged original. | Reviewer pass |
| `02-storage.md` | Drafted and revised (about 525 lines). Index ids for indexable artifacts (STO-108), `get_vectors`, graph generation (STO-154), relocation (STO-155), tables for `llm_cache`, `result_cache`, golden queries, `eval_records`, `link_suggestions`. Left: open points 1, 6 and 8 need tests at M0 or M1; 4 waits on spec 12; 9 on spec 11. | Reviewer pass |
| `03-ingestion.md` | Drafted and revised. Folder and file sources are identified by root name and relative path (ING-011, ING-014: an owner question below); a missing sizing tokenizer refuses ingestion. | Reviewer pass |
| `04-retrieval-tiers.md` | Drafted on Opus (about 575 lines). Seven of nine open points settled. Left: the switch key form (spec 12), unmeasured defaults. | Reviewer pass |
| `05-query-pipeline.md` | Drafted on Opus (about 490 lines). Five open points settled. Left: two owner questions below, the unverified licence of the Snowball stop-word list (check before bundling), untested thresholds. | Reviewer pass; check `found_by`, `ranked_by_tier` and the signal fields against spec 14 section 1.1 |
| `06-escalation-and-diagnostics.md` | Drafted on Opus (about 475 lines). Eight open points settled. Left: one owner question below, a milestone check for spec 16, unmeasured bars. | Reviewer pass |
| `07-corpora-and-subscriptions.md` | Drafted (about 560 lines). Six open points settled. Left: an owner question on the trust cap, unmeasured host behaviour. | Reviewer pass |
| `08-conflict-resolution.md` | Drafted and revised. Names the `nli` default by reference to spec 09. | Reviewer pass |
| `09-models-and-providers.md` | Drafted and revised. `nli` default from research 08; sizing tokenizer fixed at creation (MOD-075); unusable embedder after import (MOD-159); `cancel_batch`. Left: things only measurement or the owner can settle. | Reviewer pass |
| `10-mcp-api.md` | Drafted on Opus (786 lines, 79 requirements); specifies all 44 catalog tools. **Open points not settled** (its file lists 17). The agent reported these disagreements between inputs: (a) MST-134 against OPS-034 and OPS-039 on pre-approval, so `config` refuses `data.approvals.preapproved_tools`; (b) D-038 says deleting tools need approval each call, but the catalog gives none to `snapshot` delete or `export_corpus` overwrite (the draft follows the catalog); (c) spec 01 lets `open_source` return the original's path, spec 07 says no tool returns a corpus path; (d) spec 07 is inconsistent on whether `config` writes profiles; (e) `verification` is a string in the compact package and an object in the expanded one (the draft adds `verification_detail`); (f) "corpus not found" error codes differ between specs. Also: the approval flag is per tool, so conditional cases use elicitation or a pending approval; `work_next` and `work_submit` are `admin`, so host-delegated work needs `admin` enabled; `search` cursors expire during embedding backfill; MCP protocol facts not in research 06 are unchecked; the master spec lacks `batch_id` and `wi_` work-item identifiers and a root for server settings. Loosely described tools it read literally: `subscription_list`, `corpus_configure`, `link_groups`, `tier_analyze`, `ruling_save`, `snapshot`, `golden_add`, `model_assign`, `eval_run`, `ingest`, `related`. | Settle its open points ("Resume here", step 3) |
| `11-plugin-and-cli.md` | Not started. Needs spec 10. | Brief below |
| `12-configuration.md` | Not started. Needs spec 15. | Brief below |
| `13-operations.md` | Drafted (about 480 lines). Eight of eleven open points settled. Left: open point 1, the export of originals flagged as holding a secret, waits on spec 15; an owner question below; unmeasured figures. | Settle open point 1 from spec 15; reviewer pass |
| `14-evaluation-and-telemetry.md` | Drafted (about 520 lines). Defines "significantly better" and "not significantly worse" once (section 6.4). Left: two owner questions below, five points that need real data. | Reviewer pass |
| `15-security-and-privacy.md` | Drafted (498 lines, 112 requirements). **Open points not settled.** It decides spec 13's open point 1 in SEC-102: exporting flagged originals needs `include_flagged_originals`, the user setting `ask` (not `deny`), and a person's confirmation that no pre-approval or budget can stand in for; snapshots keep flagged originals; `open_source` never returns a flagged original's path. Its open points: (1) the cloud permission covers all corpus content, figure images included, and query-only cloud calls are refused for `local_only` corpora without prompting for `unset` ones; (2) `retrellys approve --deny` records `local_only`, and a new `privacy.cloud_policy = never` setting; both go beyond D-039, so they are owner questions; (3) specs 01 or 02 must store per-version secret findings and the scan mode, and say which rule-set versions join the processing fingerprint; (4) release signing and catalog key custody; (5) a locale-independent Windows access-list check; (6) SQLite `secure_delete`; (7) all thresholds `[CAL]`; (8) the poisoning anomaly flag from research 05 is specified nowhere; (9) a pending-approval kind `cloud_permission`, answered at the session-start `status` call, needs specs 11 and 13; (10) default hub and catalog hosts in `security/endpoints.toml`. It asks for: a `content_notice` field in the evidence package (master spec), `x-untrusted` marks on spec 10 result fields, `set_cloud_permission` in spec 07, `retrellys privacy set` and `retrellys secrets test` in spec 11, and an enrichment subagent that holds only `work_next` and `work_submit` (spec 11). | Settle its open points and record spec 13 open point 1 as settled ("Resume here", step 3) |
| `16-roadmap.md` | Not started. Needs every other spec. | Brief below |

`docs/specs/README.md` shows the status of each file and must be kept in step.

## Research

Done: reports 01 to 08 in `docs/research/`. Report 08 (`nli` models) found that
no three-way contradiction-detection model has a publisher statement of
commercially usable training data, so under strict provenance conflict
detection is rule-only. Specs 11 and 15 must say so where the user chooses that
setting. No research is owed.

## Questions for the project owner

Raise these when the specification is presented for review. The drafts follow
the stated reading until the owner decides.

1. **Signing key** for the community model catalog (spec 09): who holds it and
   how it rotates. Needed before the online catalog ships in M3.
2. **Copyright line** in `NOTICE` ("The RetrellysRAG authors"): confirm or
   replace.
3. **A new model role, `query_assist`** (master section 7; spec 04). Short LLM
   calls inside a query (phrasings, hop queries, sub-queries, relevance tests,
   report ratings, follow-up questions) fit no existing role. Running them under
   `summarize` would put 50 relevance tests on the low-volume model. The drafts
   add the role with the high-volume model as default, in line with D-035.
4. **How folder and file sources are identified** (spec 03, ING-011, ING-014).
   By the root's name and the path relative to the root, so identifiers survive
   a moved folder or an import on another machine. The cost: every folder and
   file root has a name, and a file under two roots belongs to the root
   declared first.
5. **Trust cap by layer** (spec 07, COR-122). Session and project layers can
   lower a corpus's trust tier but not raise it, so a repository file or an
   injected instruction cannot steer conflict resolution. D-024 has no such
   limit.
6. **Spec 07 choices:** the cloud permission is machine-local and resets to
   `unset` on import; access rules are changed only through `config` or the
   CLI; a renamed corpus keeps its old name as an alias; a corpus belongs to at
   most one linked group.
7. **Per-corpus escalation "in either direction"** (spec 06 open point 6).
   D-010 allows a corpus to be made more automatic than the default; the master
   spec's modes only go as far as the default or less. Is a mode wanted that
   builds costly tiers without asking, within a budget, or do standing budgets
   (spec 13) cover it?
8. **What `deep` means** (spec 05 open point 5). A deeper step still needs a
   weak-result signal at `deep`, so a deep query with strong results runs
   nothing extra unless the caller names steps. Alternative: `deep` always runs
   the step the shape calls for.
9. **Weak-result signals at T1** (spec 05 open point 6). Signals start at T2,
   so a T1 corpus never goes deeper on its own; raw values are still logged so
   the 100-query warm-up starts early.
10. **Operations with no MCP tool** (spec 13 open point 9): the near-duplicate
    report, the audit trail, the spend report, cache clean-up, restoring an
    original, removing all data. CLI only. Should agents run any of them?
11. **Noise margin** for "not significantly worse" (spec 14, EVL-095). The
    draft uses 0.02, which needs about 860 test queries; on an ordinary golden
    set the embedder swap check (MOD-158) will rarely pass. 0.05 needs about
    140. Recommendation: 0.05.
12. **Interleaving** (spec 14, section 4.3). The most sample-efficient tier
    comparison, but it changes the list the caller receives on sampled queries.
    No decision asks for it; the draft has it off by default. Keep or remove?
13. **Vectors at half precision in SQLite** (spec 02, STO-100). Halves database
    size; the search file stays float32. Confirm, or make float32 the default.
14. **Share-alike training data** of the default `nli` model (SNLI, CC BY-SA
    4.0; research 08, section 3). Whether share-alike reaches trained weights is
    a legal question. The catalog discloses it (D-034). Raise it with the legal
    review the IP register already recommends.

## Briefs for the remaining files

Add to every dispatch: today's date; "Follow docs/prompts/agent-spec-writer.md
exactly. Read the spec files already written that this file depends on. Aim for
500 lines or fewer. Write the file to disk as soon as a complete draft exists,
then refine it."; the needs table of the brief; a "Boundaries" section naming
the specs not yet written and what to leave to them; and the request to close
the body with a "need, from, met by" table and finish with the final message
the standing brief asks for.

### 10 - MCP API (`API`), on Opus

**What it is.** The exact external contract of the MCP server, compiled from
every other spec. It changes no behaviour. Where specs disagree about a tool, or
a description is too loose to write parameters, write the most literal reading
and list the point under "Open points". Length: aim for 600 lines, at most 800;
define shared types once and give each tool one compact block. Use parameter and
result tables, not JSON Schema text.

**Decisions:** D-001, D-003, D-026, D-038.

**Inputs:** research 06 (all); the master spec (all; sections 5, 8, 9, 11); the
tool sections of every owner spec:

| Owner spec | Tools |
|---|---|
| 01 (section 13) | `open_source`, `verify_citation` |
| 03 (section 18) | `ingest`, `sync`, `document_list`, `document_remove` |
| 05 (tools section; sections 2, 9 to 12) | `search`, `expand`, `related` |
| 06 (tools section) | `tier_status`, `tier_analyze`, `tier_set`, `tier_pin` |
| 07 (section 14) | `corpus_list`, `corpus_info`, `corpus_create`, `corpus_configure`, `corpus_delete`, `subscription_list`, `subscribe`, `unsubscribe`, `link_groups` |
| 08 (section 13) | `conflict_list`, `ruling_save`, `ruling_list`, `ruling_revoke` |
| 09 (section 17) | `model_list`, `model_bakeoff`, `model_assign`, `work_next`, `work_submit` |
| 13 (section 17; sections 4, 6) | `status`, `job_status`, `job_cancel`, `export_corpus`, `import_corpus`, `snapshot`, `originals_purge` |
| 14 (section 12) | `feedback`, `eval_run`, `eval_report`, `golden_add`, `query_log` |
| 12 | `config` |

**Scope:** (1) conventions for every tool: shared types, defaults, unknown
parameters, the result envelope (`notices`, `next_cursor`, `job_id`), the error
shape (MST-100) and how errors travel over MCP; (2) one block per tool, grouped
as in D-038: purpose, toolset, approval rule, parameter table, result fields,
error codes from the owner spec, cost class where a job starts; (3) the evidence
package on the wire, compact and expanded, with the `answer` object (MST-089)
and where spec 15's envelope wraps text, token budget and output-size limits;
(4) paging: cursor format, lifetime, an index-epoch change between pages; (5)
jobs over the API; (6) approval behaviour (MST-131 to MST-134): metadata flags,
elicitation, the pending-approval result; (7) toolsets (MST-130), enabling
`admin`, a call outside the enabled toolset, `alwaysLoad` (MST-132); (8) spec
07's access check in every handler, a hidden corpus indistinguishable from a
missing one; (9) `kb://` resources: version pin, fragments, what a read returns,
listing, relation to `open_source`; (10) the server-instructions text within
4,096 characters, for an agent with only the `query` toolset, with its character
count; (11) the rule for tool descriptions and a size budget for the `query`
toolset's definitions; (12) API versioning and breaking changes; (13) host
differences; (14) conformance tests; (15) milestones.

**Needs:**

| From | Need |
|---|---|
| Master section 11 | Every one of the 44 catalog tools specified; a closing count. |
| MST-131, MST-132 | `requiresUserInteraction` on tools needing approval each call, including the conditional cases (`link_groups` applying a link, `config` writes, `snapshot` restore, `query_log` purge, `import_corpus` replacing a corpus, paid `model_bakeoff` and `eval_run`); `alwaysLoad` on `search` only. |
| MST-133; spec 13 section 6 | The pending-approval result with `approval_id`; no tool approves. |
| Spec 07 | `check_access` in every handler. |
| Spec 05 | Schemas for its request parameters and the evidence package, `answer` and explain mode. |
| Spec 14, EVL-002 | Agent name and version from the initialize handshake; `session_id` made by the server. |
| Spec 08 open point 5 | No tool tags one source's authority; `corpus_configure` does it. |
| Spec 13 open point 9 | List the CLI-only operations; add no tools for them. |

**Boundaries:** the master catalog is fixed: add, rename or remove no tool. Spec
12 not written: specify `config` from the catalog and D-038 and mark its details
as depending on spec 12. Spec 15: refer to its envelope and cloud-permission
prompt by name. Spec 11: CLI syntax is its.

### 15 - security and privacy (`SEC`)

**Decisions:** D-039; the security posture in D-038; the guardrails of D-028;
the privacy side of D-018 and D-023.

**Inputs:** research 05 (section 5, especially 5.5); research 06; research 03
(model formats, custom code, supply chain); research 08 section 1; the master
spec (MST-021, MST-022, MST-086, MST-124, MST-125, MST-131 to MST-134, section
1.2, the `privacy` root, the cloud-permission vocabulary); spec 05 (how it
applies the envelope); spec 03 (section 7, ING-095, section 6); spec 09
(section 5, MOD-030, sections 8, 9, 12); spec 07 (section 13, the cloud
permission's storage, the project file's limits, COR-122); spec 13 (sections 4,
6, 7, 8 and open point 1); spec 14 (EVL-008, EVL-017, EVL-018, section 13); spec
04 (TIR-006); spec 08 (the LLM judge); spec 06 (where tier builds send text);
spec 02 (STO-013, section 2); spec 01 (section 13).

**Scope:** (1) threat model and what is out of scope; (2) the
untrusted-content envelope: exact form, escaping, the standing instruction, its
limits; (3) instructions hidden in documents (ING-095); (4) secret detection and
masking: rules, entropy rule, allow-list, the mask (`*` repeated to the same
length), what is recorded, masking of agent-supplied text before logging; (5)
originals holding a secret: `open_source`, export, snapshots; (6) model-file
safety: formats, pickle and custom code refused unless allow-listed, hashes,
catalog signatures; (7) network policy: the complete list of approved uses
(providers, approved downloads, the opt-in community catalog, provider
discovery, the scout's hub queries, a user-declared URL source, git remotes only
if asked), an offline switch, how a blocked call is reported; (8) the per-corpus
cloud permission (D-039) as numbered steps, what counts as sending text
(including `query_assist`, the judge, answer mode, evaluation judges, drafted
golden queries, figure description), `local_only`, a host that cannot ask; state
that evidence returned to a cloud-hosted agent leaves the machine by the user's
choice of agent, and that a `local_only` corpus is never sent to a model the
plugin does not run locally, host-delegated work included; (9) security
properties of approvals; (10) what access rules do and do not protect; (11)
credentials; (12) data at rest and file permissions; (13) query-log privacy; (14)
export hygiene; (15) dependency supply chain; (16) poisoned corpora; (17) strict
provenance leaves conflict detection rule-only; (18) keys under `privacy`; (19)
milestones: envelope, scan, network policy and file permissions in M1; model-file
safety with the first download (M1); the cloud-permission flow with the first
cloud LLM use (M4).

**Needs:** spec 03 section 22 (scan, mask, injection check, URL fetching as an
approved network use); MST-125 (flagged originals); MOD-030; spec 09 sections 8,
9, 12 and MOD-110 (`safe_format`, `requires_custom_code`, catalog signature,
download hashes, hub hosts on the allow-list); TIR-006 (the check before any
cloud LLM step; what `unset` does to a job and to a query step); spec 05 (the
envelope function and the cloud-permission check it calls); spec 07
(`get_cloud_permission`); spec 13 section 4 step 2 and open point 1; spec 14
EVL-018 and section 13.

**Boundaries:** owns no tool. Promise only what a test can check: the envelope
reduces, and does not remove, the risk of injected instructions; a hostile local
user is out of scope.

### 12 - configuration (`CFG`)

Compiled from every other spec: every key with type, default and meaning; the
layers and how they combine; file locations and formats; environment variables;
validation; `config explain`; which keys a project file may not set; the
`config` tool.

**Inputs:** every spec's configuration-key table (02 section 20, 03 section 20,
04 section 14, 05, 06, 07 section 15, 08 section 14, 09 section 18, 13, 14
section 14, 15) and spec 10's `config` block. Where two specs give the same key
different defaults or types, list it under "Open points".

**Needs:**

| From | Need |
|---|---|
| Specs 04 and 07 | The spelling of switch keys. Switch names contain dots, so the drafts write `tiers.switches."index.dense"`. |
| Spec 02, STO-011 | `RETRELLYSRAG_HOME` and the data-home resolution order. |
| Spec 02 open point 4; spec 07 section 5 | The corpus layer is the `corpus_settings` table in `corpus.db`; which keys affect queries and so raise the index epoch when written (STO-151). |
| MST-134; spec 13 OPS-039; spec 07 section 9 | Keys a project file, a per-call parameter or a tool call may not set: approvals, budgets, the custom-code allow-list, access rules, credentials. |
| Spec 07 section 15 | Profiles and linked groups live in the registry; `config explain` shows them read-only. |
| Spec 13 OPS-039 | `config` writes need approval on every call. |
| Spec 10 | The `config` tool's parameters as spec 10 drafted them. |

### 11 - plugin and CLI (`PLG`)

**Decisions:** D-001, D-038. **Inputs:** research 06; spec 10; the tools and
CLI mentions in every spec.

**Scope:** the plugin manifest; the MCP server entry; setup prompts; each skill
with its purpose and outline (usage, setup, ingestion, escalation review,
conflict resolution, model bake-off and scout, golden set and tier comparison,
linking corpora, administration); the subagents (enrichment worker, model scout,
evaluation judge); the session-start hook; packaging and installation; setup on
other MCP hosts; the full `retrellys` command tree, including `approve`,
`worker`, `mcp` and `doctor`.

**Needs:**

| From | Need |
|---|---|
| Spec 13, sections 1, 6, 13, 15 | Syntax for the CLI-only operations: `approve` (OPS-081: interactive terminal only, no flag that approves without a person), `doctor`, `clean`, `audit`, `budget`, `duplicates`, `originals restore`, `uninstall-data` (OPS-263). |
| OPS-223, OPS-224; ESC-111; spec 07 section 12.2; ING-311 | The session-start hook calls `status` brief and shows notices, pending approvals, pending tier recommendations and the open link-suggestion count. |
| Spec 02, STO-191 | `retrellys worker` with `--idle-exit` and `yield`. |
| Spec 02, STO-019 and open point 9 | How the host exposes the plugin's own data directory (caches only). |
| Spec 02, STO-011 | `--data-home` and the setup prompt that writes the data-home redirect. |
| Spec 07, sections 7 and 10 | How the agent's MCP configuration selects a profile; `retrellys profile` commands. |
| Spec 09, MOD-110 and section 9.3 | The scout skill (web research by the agent; drafts through `model_assign` with `action = draft`). |
| Spec 09, section 4 | The enrichment-worker subagent (`work_next`, `work_submit`). |
| Spec 14, section 9 | The blinded evaluation-judge subagent. |
| Research 08 | The setup skill says strict provenance leaves conflict detection rule-only. |

### 16 - roadmap (`RDM`)

Decision: D-041. For each milestone M0 to M7: what it delivers, the requirement
IDs it covers, what it depends on, its exit criteria, and its risks. Every
requirement ID in every spec appears in exactly one milestone.

**Inputs:** the milestone section of every spec. Where two specs place related
requirements in different milestones, the dependency wins and the conflict goes
in "Open points".

**Checks it must make:** spec 06 puts `tier_set` and a basic `tier_status` in
M2, ahead of the engine in M3; spec 14 puts a minimal evaluation harness in M1
because D-036 says it ships in the first release; spec 13 puts no paid operation
before M4 (OPS-281); spec 13's corpus-wide conflict audit (OPS-280) is in no
milestone and is listed as "not planned", not dropped. With about 1,500
requirements, use ID ranges per spec per milestone, and give the mechanical
check that every ID falls in exactly one range.

## Review pass, after all files exist

1. Mechanical checks: the script above; every tool in the master catalog is
   specified in its owner spec and in spec 10; every configuration key appears
   in spec 12; no placeholder words (`TBD`, `TODO`, `to be defined`, `etc.`).
2. Dispatch the `spec-reviewer` agent on each file, two at a time. Fix the
   must-fix findings. For spec 05, the reviewer checks `found_by`,
   `ranked_by_tier` and the signal fields against spec 14 section 1.1.
3. Set each file's status to `in review` in `docs/specs/README.md`. Commit.
4. Present the specification and the owner questions above. On approval, set
   status to `approved`, and log any decision the owner makes with the
   `change-decision` skill.
5. Then use the `start-milestone` skill for M0.
