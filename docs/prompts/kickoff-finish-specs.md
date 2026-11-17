# Kickoff: finish the specification

Use this prompt to resume the RetrellysRAG specification in a new session. It
records what is done, what remains, the rules that have worked, and the brief for
each file still to write.

## Resume here

Last updated 2026-11-16. All seventeen files exist. The review pass is under way:
specs 00 to 08 are reviewed and fixed. Reviewers for specs 09 and 10 were running
when this was written; their reports are not yet in the findings file.

1. Read `CLAUDE.md`, `docs/README.md`, `docs/specs/README.md` and the end of
   `docs/decisions/decision-log.md`. Run `git status` and `git log --oneline -10`.
2. Spec 16 is committed as a draft and its check passes. Its open points are
   settled except 5 (`RetrievalStats` milestone), which goes in with the spec 04
   review fixes, and 4 and 8, which are owner questions.
3. Review pass. `docs/prompts/review-pass-findings.md` holds every report and
   what was done about each finding. Open work, in this order:
   - Specs 09 and 10: if the findings file has no section for one, dispatch its
     reviewer again.
   - Not yet reviewed: specs 11, 12, 13, 14, 15 and 16.
   - The cycle for each spec, two agents in flight at most:
     (1) `spec-reviewer` (Sonnet, high effort) with
     `docs/prompts/agent-spec-reviewer.md`, naming the decisions that matter and
     the checks particular to the file. (2) Copy its report into the findings
     file as a new section with every finding `open`, add the row to the
     "Reviewed" table, commit. Keep local user paths out of it. (3) `spec-writer`
     (Sonnet, high effort) fixes the findings: it edits only its own spec and
     writes `docs/prompts/review-fix-report-NN.md` with a state per finding, new
     requirements with their milestone, "Needed in other files" and "For the
     project owner". (4) Merge the report: set the states in the findings file,
     apply the changes other files need (spec 16's map rows, spec 12's keys),
     add the owner points as a numbered question below, update the state table,
     delete the report. (5) Run both checks and commit.
   - If a `review-fix-report-NN.md` exists, step 4 is pending for that spec.
   - Left open on purpose: keys for spec 03's parser heuristics (M1 plan);
     spec 02's platform claims (M0 plan); raising `conflicts.top_n` to 12
     (owner question 34).
   - A fix that adds a requirement must fall inside a range of spec 16's map;
     run spec 16's check (its section 11.1) after each round.
4. Run the mechanical check below after every round of edits and commit.
5. When every file is reviewed and fixed, set each status to `in review` in
   `docs/specs/README.md` and present the specification with the owner questions
   (35 so far).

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

  On 2026-11-16, with spec 16 drafted and the review fixes for specs 00 and 08
  made, it reported 1,781 IDs, no duplicates and no undefined references, and
  spec 16's check reported no problems.

## State

| File | State | Still owed |
|---|---|---|
| `00-master-spec.md` | Written; extended by each draft: identifiers (`approval_id`, `holder_id`, `golden_id`, `run_id`, `bakeoff_id`, `session_id`, `snapshot_id`, `recommendation_id`, `item_id`, `batch_id`), the `query_assist` role, the terms graph generation and trial, MST-089 (`answer` object), MST-094 (transient job), MST-203 (`content_notice`), `verification_detail`, the security rule sets in the processing fingerprint (MST-126), root descriptions. Approval rules reworded: a conditional tool carries no host flag and the server confirms every gated action itself (MST-131); pending approvals depend on elicitation alone (MST-133); pre-approval is never set by a tool and never covers the cloud permission or flagged exports (MST-134). | Reviewed 2026-11-16; findings fixed or sent to the owner (questions 15, 27, 28, 29); the worker-lease reading of D-029 is owner question 31 |
| `01-data-model-and-provenance.md` | Drafted and revised. `parse_status` gains `no_text`; DAT-147 allows a short-lived orphaned vector; propagation step 8 states the cache rule; no `community` artifact kind; effect of turning `history_searchable` off; a sync never re-stores a purged original; per-version secret findings and scan facts (DAT-060); a stored URL may differ in an export (DAT-061). | Reviewed 2026-11-16; all findings fixed |
| `02-storage.md` | Drafted and revised (about 530 lines). Index ids for indexable artifacts (STO-108), `get_vectors`, graph generation (STO-154), relocation (STO-155), tables for `llm_cache`, `result_cache`, golden queries, `eval_records`, `link_suggestions`, `secret_findings`; `secure_delete`; `kind` on pending approvals. Left: open points 1, 6 and 8 need tests at M0 or M1; 4 waits on spec 12; 9 on spec 11. | Reviewed 2026-11-16; all must-fix findings fixed (by `spec-writer`); platform claims to test in the M0 plan (open point 10); owner question 31 |
| `03-ingestion.md` | Drafted and revised. Folder and file sources are identified by root name and relative path (ING-011, ING-014: an owner question below); a missing sizing tokenizer refuses ingestion; secret findings are stored per version (ING-094). | Reviewed 2026-11-16; findings fixed except keys for parser heuristics (M1 plan); owner questions 23 and 24 |
| `04-retrieval-tiers.md` | Drafted on Opus (about 575 lines). Seven of nine open points settled. Left: the switch key form (spec 12), unmeasured defaults. | Reviewed 2026-11-16; all findings fixed (by `spec-writer`); owner question 32 |
| `05-query-pipeline.md` | Drafted on Opus (about 490 lines). Five open points settled. Left: two owner questions below, the Snowball stop-word list (the site's licence is 3-clause BSD; read the list file itself before bundling), untested thresholds. `found_by`, `ranked_by_tier` and the signal fields were compared with spec 14 sections 1.1, 2.1 and 4 on 2026-11-16 and agree. | Reviewed 2026-11-16; all must-fix findings fixed (by `spec-writer`); owner question 34 |
| `06-escalation-and-diagnostics.md` | Drafted on Opus (about 475 lines). Eight open points settled. Left: one owner question below, a milestone check for spec 16, unmeasured bars. | Reviewed 2026-11-16; all must-fix findings fixed (by `spec-writer`); owner question 35 |
| `07-corpora-and-subscriptions.md` | Drafted (about 565 lines). Six open points settled. Since specs 10 and 15: an access action for every tool (section 13), `set_cloud_permission`, security keys written by `config` only, profiles written by the CLI only. Left: an owner question on the trust cap, unmeasured host behaviour. | Reviewed 2026-11-16; all findings fixed (by `spec-writer`); owner question 33 |
| `08-conflict-resolution.md` | Drafted and revised. Names the `nli` default by reference to spec 09. | Reviewed 2026-11-16; findings fixed or sent to the owner (questions 25, 26, 27) |
| `09-models-and-providers.md` | Drafted and revised. `nli` default from research 08; sizing tokenizer fixed at creation (MOD-075); unusable embedder after import (MOD-159); `cancel_batch`. Left: things only measurement or the owner can settle. | Reviewer pass |
| `10-mcp-api.md` | Drafted on Opus (about 800 lines, 81 requirements); specifies all 44 catalog tools. Open points settled except: 4 and 6 (owner questions 15 and 16 below), the third-toolset half of 10 (owner question 17), 11 and 17 (measure at M1), the milestone half of 15 (spec 16), and the `clientInfo.name` Claude Code sends (unchecked; attribution only). MCP protocol facts were checked against the MCP specification, revision 2025-06-18. The server instructions carry spec 15's standing instruction (2,577 characters). The `config` block follows spec 12; `work_submit` takes `reported_model`. | Reviewer pass |
| `11-plugin-and-cli.md` | Drafted on Sonnet (about 500 lines, 124 requirements). Open points settled except: 3, 6 and 8 (owner questions 17, 16 and 22 below); whether an empty plugin option reaches the server as an empty variable, the first-start build time and other hosts' configuration files (M1); `[CAL]` values. Claude Code plugin facts (manifest fields, `userConfig`, variable substitution, the `SessionStart` hook, skill and agent frontmatter) were checked against the Claude Code documentation on 2026-11-16. The hook's output reaches the agent's context, not the user's screen, so the digest asks the agent to pass on what needs a decision. | Reviewer pass |
| `12-configuration.md` | Drafted on Sonnet (about 670 lines, 108 requirements; the conformance tests are CFG-900 to CFG-915). Open points settled except: 5 (the TOML writer: `tomlkit`, MIT, to confirm in the M0 plan) and 9 (per-key ranges, filled in each milestone's plan). Settled with it: one per-query spend ceiling (`budgets.query.*`; spec 05's duplicate keys are gone); tier tuning keys may be set per corpus; `models.default_provider` (spec 09); the result-cache key uses spec 12's `settings_fingerprint`; a pre-approval never covers a `config` write (MST-134). | Reviewer pass |
| `13-operations.md` | Drafted (about 480 lines). Open point 1 settled by SEC-102. Since specs 10 and 15: the `cloud_permission` request kind (OPS-088), the export gate (OPS-107), a security row for `doctor`, pre-approval reworded (OPS-034, OPS-039). Left: an owner question below; unmeasured figures. | Reviewer pass |
| `14-evaluation-and-telemetry.md` | Drafted (about 520 lines). Defines "significantly better" and "not significantly worse" once (section 6.4). Left: two owner questions below, five points that need real data. | Reviewer pass |
| `15-security-and-privacy.md` | Drafted (500 lines, 112 requirements). Open points settled except: 1, 2, 6 and 10 (owner questions 18, 19, 1 and 20 below); the Windows access-list check and the endpoint lists (when M1 and M3 are planned); `[CAL]` thresholds. `status` stays read-only: a pending cloud-permission question is asked again when the call is repeated or the job resumed, or is answered at a terminal (section 9.2, step 8). Still owed by specs 11 and 12: see their briefs. | Reviewer pass |
| `16-roadmap.md` | Drafted on Sonnet 2026-11-16 (650 lines, 34 requirements: RDM-001 to 006, 100 to 172, 200 to 203, 210). Holds M0 to M7 with goal, what a user can do, deliveries by spec, dependencies, exit criteria and risks; the requirement map (every prefix covered from 001 to 999); the check script (section 11.1), which passes. Open points 1, 2, 3, 6 and 7 are settled in specs 15, 06 and 16 (ESC-184; ESC-100 and SEC-112 delivered in parts; the worker loop is M0 and the `worker` command M1). Left: 5 (`RetrievalStats` milestone, with the spec 04 fixes); 4 and 8 are owner questions (30, and the list of questions that move milestone content). | Reviewer pass |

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
   how it rotates. Needed before the online catalog ships in M3. With it:
   whether releases are signed and published with trusted publishing (spec 15
   open point 6, SEC-306).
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
    original, removing all data, and defining a named profile (spec 07,
    section 10). CLI only. Should agents run any of them?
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

15. **Approval rules in the tool catalog** (spec 10 open points 1 and 4).
    MST-131 now says a tool whose rule is conditional carries no host approval
    flag, because the flag would also gate its reads; the server confirms the
    gated action itself. D-038 says tools that delete need approval on every
    call, yet the catalog gives none to `snapshot` `delete`, `export_corpus`
    `overwrite`, removals by `sync` and `link_groups` `unlink`. The drafts
    follow the catalog. Recommendation: gate `snapshot` `delete` and
    `export_corpus` `overwrite`; leave `sync` (it has the mass-removal guard)
    and `unlink` (it deletes nothing). The same holds on the spend side (D-026,
    D-038 "spend money"): `model_bakeoff`, `eval_run`, `golden_add` and
    `corpus_configure` carry no host flag, because only some of their calls
    spend; the server asks for consent through elicitation before a paid run
    or a spend key. Confirm that this meets D-026 and D-038, or mark the whole
    tools "yes" and accept a question on their free calls too.
16. **`model_assign` asks on every call** (spec 10 open point 6), so storing a
    scout draft or running a gate asks too, though neither assigns, downloads
    or spends. Recommendation: make its rule conditional, with approval for
    `assign`, the embedder switch, `rollback` and `download` only.
17. **Host-delegated work needs the `admin` toolset** (spec 10 open point 10).
    `work_next` and `work_submit` are `admin` tools, so a session must enable
    all of `admin` for its enrichment subagent. Options: (a) as drafted, the
    setup prompt offers `admin` and delegated work says it needs it; (b) a
    third toolset holding only the two work tools, which departs from D-038's
    two toolsets; (c) the Claude Code plugin enables `admin` by default, since
    Claude Code defers tool loading. Recommendation: (b).
18. **What the cloud permission covers** (spec 15 open point 1). D-039 speaks
    of a corpus's text. The draft applies the permission to all corpus content,
    figure images included. A call that sends only the query is refused for a
    `local_only` corpus and is not asked about for an `unset` one.
19. **Two additions beyond D-039** (spec 15 open point 2). `retrellys approve
    --deny` on a cloud-permission request records `local_only`, so the
    question is not asked again each session. A new setting
    `privacy.cloud_policy = never` treats every corpus as `local_only`.
20. **Poisoning anomaly flag** (spec 15 open point 10). Research 05 (5.5)
    proposes flagging a new document that nearly duplicates the top results of
    a high-traffic query. No spec carries it. Add it, or leave it out?
21. **Pre-approving destructive tools** (MST-134, OPS-034). A user can name any
    tool in `data.approvals.preapproved_tools`, a destructive one included,
    and it then acts without a question (audited, and shown by `status`). The
    cloud permission and exports of flagged originals are never covered.
    Alternative: destructive tools can never be pre-approved. Already fixed on
    the strength of D-021: `ruling_save` and `ruling_revoke` can never be
    pre-approved (MST-134, CFL-140).

22. **Distribution** (spec 11 open point 8). The package index and package
    name, how the plugin is listed in a marketplace, and whether the launcher
    may assume `uv` is installed. Needed before M1 ships.

23. **Three readings of D-037 in spec 03** (its open point 3). (a) D-037 lists
    scan before parse; the scan needs text, so it runs after parsing. (b) D-037
    calls the table summary a chunk; D-020 says generated text is never source
    text, so the summary is a derived artifact that is indexed like a chunk
    (MST-066). (c) D-037 turns `tables` on when a layout parser is installed;
    spec 03 turns it on for every format that carries table structure and needs
    layout analysis only for PDF. Confirm, or amend D-037.
24. **An MPL-2.0 dependency** (spec 03 open point 1). `httpx` (BSD-3-Clause)
    requires `certifi`, which is MPL-2.0; both were checked on 2026-11-16. The
    Anthropic and OpenAI SDKs depend on `httpx`, so `certifi` cannot be avoided
    while those SDKs are used (D-035). D-009 allows MIT, Apache and BSD for
    bundled dependencies, and ING-122 keeps MPL-2.0 packages out. Recommendation:
    allow MPL-2.0 for a named, unmodified dependency that is installed and not
    vendored, since its copyleft covers only changed MPL files; record it as a
    decision.

25. **When a ruling expires** (spec 08 open point 7). D-021: rulings are "tied
    to content hashes (expire when a source changes)". Spec 08 reads the hash
    as the passage's: a ruling lapses when a member passage's text changes or
    its source is removed, and survives an edit elsewhere in the document.
    Alternative: any new version of a member's source lapses the ruling.
    Recommendation: keep the passage reading; the other makes every ruling on
    a living document lapse at its next edit.
26. **`resolution = strict`** (spec 08 open point 8). D-013 keeps every losing
    claim in the results and rejects "resolve and hide losers"; D-015 says a
    trust tier never removes the lower-trust claim. `strict` takes losing
    claims out of the ranked evidence and lists them in the conflict record's
    `withheld` field with address, reason and a quote. It is never the
    built-in default. Options: (a) keep as drafted; (b) keep, but claims that
    lost only on trust tier stay in the ranked evidence; (c) drop `strict`.
    Recommendation: (a), recorded as a decision, since the loser stays in the
    package and the caller asked for it.
27. **An eighth conflict type, `intra_document`** (master open point 1; spec
    08 open point 9). D-021 lists seven. The drafts add a type for a
    contradiction inside one source version: no policy picks a side, and the
    user is told the document contradicts itself. Recommendation: keep it and
    record it as a decision.
28. **T4 escalates automatically, with notice** (master open point 2;
    ESC-081). D-010 makes tiers that need heavy indexing wait for approval.
    The T4 build is `cpu-heavy` and free of charge; the drafts start it as a
    trial with a notice and a time estimate, and the user may defer or cancel
    it. Options: (a) as drafted; (b) T4 always waits for consent, like T3 and
    T5; (c) automatic when the estimate is under a time bar, consent above
    it. Recommendation: (c), which keeps free upgrades frictionless and rules
    out a surprise build of hours, the two aims D-010 states.
29. **Contributing tier per item** (master open point 3). D-036 says the
    response reports which tier contributed each item. The compact form gives
    the tier per corpus and each item names its corpus; the per-item
    contributing tier is in the expanded form only, to keep the compact form
    small (MST-085). Recommendation: keep; confirm.

30. **T0 in the first release** (spec 16 open point 4). D-011 says T0 is
    available but not the default. In the drafts a new corpus is T1 and only
    `tier_set`, which arrives in M2, changes the tier, so the first release
    (M1) builds and tests T0 but no user can select it. Options: (a) as
    drafted, T0 selectable from M2; (b) a `tier` parameter on `corpus_create`
    limited to T0 and T1, so M1 offers T0. Recommendation: (a); M1 is already
    the largest milestone and D-041 names it "Tier 1 end to end".

31. **One worker per corpus, and heavy jobs across corpora** (spec 02 open
    point 11). D-029 says one process is elected to run background jobs.
    The drafts elect one worker per corpus (MST-032), so a machine with
    several corpora can run one `cpu-heavy` job per corpus at once, with no
    cap on the 4-core baseline. Options: (a) one lease for the whole data
    home; (b) per-corpus leases plus a machine-wide limit on concurrent
    `cpu-heavy` jobs (a new key, default 1); (c) as drafted, no limit.
    Recommendation: (b), recorded as a decision that refines D-029.

32. **Consent for eager builds at ingestion** (spec 04 open point 11). When a
    paid switch is set to `eager`, each ingestion batch hands new chunks to a
    paid job. A standing budget covers lazy work only (OPS-037, OPS-038), so
    every batch asks for consent. Options: (a) as drafted; (b) approving an
    eager switch carries a standing approval, within a budget, for chunks
    added later. Recommendation: (b), with the budget cap of OPS-036.

33. **Small confirmations from spec 07** (its open points 10 and 11). (a) A
    bad weight or trust tier stored in a project file, profile or default
    takes the default value with a notice; the entry is not skipped. (b)
    `corpus_create` with the id of a corpus hidden by an access rule answers
    `COR_ID_EXISTS`, which confirms the corpus exists; accepted because
    access rules are a guard against mistakes, not a security boundary.
    (c) An import that replaces a corpus keeps its cloud permission; an
    import that creates one starts at `unset`. Recommendation: confirm all
    three.

34. **Confirmations from spec 05** (its open points 10 and 12, and QRY-080).
    (a) The minimum share per corpus (D-015) is applied in the rerank pool,
    so at T0, T1 and depth `fast`, where nothing is reranked, there is no
    pool and no floor; the alternative reorders a fused list against D-032.
    (b) The conflict judge spends from the per-query ceiling under its own
    consent (CFL-043), not from the step allowance, so a corpus's standing
    consent works at depth `auto`. (c) With weak-result signals off,
    confidence is `strong` or `none` only. (d) `conflicts.top_n` is 10 while
    a first page considers up to 12 candidates (8 plus slack 4), so two may
    go unanalysed; raising the default to 12 fixes it. Recommendation:
    confirm (a) to (c) and make the change in (d).

35. **Escalation: what approvals cover, and trial evidence** (spec 06 open
    points 13 and 14). (a) Approving a lazy change to T3 or T5 writes the
    tier and nothing more; each later lazy job asks again unless a standing
    budget exists. The alternative lets the approval screen create a
    standing budget in the same step. (b) With a local model, T3 or T5 is
    `cpu-heavy` and the `tier_set` approval itself is the consent. (c) At
    5 % shadow sampling a trial needs about 600 queries for 30 informative
    comparisons, so many trials end `unproven`; options are to leave it,
    raise sampling to 10 % during a trial, or lengthen the trial.
    Recommendation: (a) and (b) as drafted; for (c) leave it and revisit
    after the first calibration in M3.

## Briefs for the remaining files

Add to every dispatch: today's date; "Follow docs/prompts/agent-spec-writer.md
exactly. Read the spec files already written that this file depends on. Aim for
500 lines or fewer. Write the file to disk as soon as a complete draft exists,
then refine it."; the needs table of the brief; a "Boundaries" section naming
the specs not yet written and what to leave to them; and the request to close
the body with a "need, from, met by" table and finish with the final message
the standing brief asks for.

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
| Spec 10, `config` block and section 20 | The `config` tool's parameters as spec 10 drafted them (`get`, `explain`, `set`, `unset`; scope `user` or `corpus`); its error codes `CFG_KEY_UNKNOWN`, `CFG_VALUE_INVALID`, `CFG_KEY_NOT_WRITABLE`; spec 10's own keys. `--toolsets` and `RETRELLYSRAG_TOOLSETS` are server arguments, not keys. |
| MST-134; OPS-039 | `data.approvals.preapproved_tools` is refused by the `config` tool (`CFG_KEY_NOT_WRITABLE`) and changed only with the CLI at a terminal or in the file. Give one table of who may write each key group: project file, `corpus_configure`, the owning tool, the `config` tool, CLI only. |
| Spec 15 section 20; spec 07 section 5 | Every key of spec 15. The security keys (`ingest.secrets.*`, `ingest.injection.*`, `ingest.limits.max_archive_*`, `privacy.*`) are written by `config` or the CLI only, never by `corpus_configure` or a project file (SEC-002). SEC-192: a `config.toml` writable by group or others disables `preapproved_tools`. |
| Spec 07 section 13 | A `config` write of a corpus's settings needs `write_settings`; a read needs `see`. |
| Specs 02, 10, 15 | Environment variables: `RETRELLYSRAG_HOME`, `RETRELLYSRAG_TOOLSETS`, `RETRELLYSRAG_OFFLINE`. |
| Spec 02 section 4 | SQLite settings that have no key (`secure_delete`, `journal_mode`) are not configurable; say so. |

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
| Research 08; SEC-331 | The setup skill says strict provenance leaves conflict detection rule-only. |
| Spec 10 open point 10; API-111; MST-130 | How the plugin enables `admin`: follow D-038 literally (`query` by default, a setup prompt offers `admin`, delegated work says it needs it) and list the alternatives under "Open points" (owner question 17). The enrichment subagent's definition holds only `work_next` and `work_submit` (spec 15, section 21). |
| Spec 10, section 21 | Syntax for every CLI-only operation it lists, including `profile`, `privacy set`, `secrets test`, and `config set` for `data.approvals.preapproved_tools` (interactive terminal only, OPS-039). |
| Spec 15: SEC-175, SEC-066, SEC-197, SEC-226, SEC-232, SEC-146 | `retrellys privacy set <corpus> <value>`; `retrellys secrets test <file>`; commands for approval-each-call tools confirm at an interactive terminal and have no `--yes`; `uninstall-data` removes credential-store entries after a separate confirmation; `doctor --report`, `--apply`, `--full`; the `--offline` flag. |
| OPS-088; spec 15 section 9.2 step 8 | The hook shows pending approvals with their kind, `cloud_permission` included, and how to answer. `retrellys approve` on such a request shows spec 15's prompt; `--deny` records `local_only`. |
| Spec 15: SEC-020, SEC-021, SEC-181, SEC-200, SEC-224, SEC-321 | Sentences the usage, setup and administration skills must carry. |
| Spec 07 section 10 | Profiles are written only by `retrellys profile`; no tool writes them. |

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
   On 2026-11-16 the tool check passed for all 44 tools except `config`, whose
   owner spec 12 was not yet written, and no placeholder word was found.
2. Dispatch the `spec-reviewer` agent on each file, two at a time, with the
   standing brief `docs/prompts/agent-spec-reviewer.md` (Sonnet, high effort).
   Copy each report into `docs/prompts/review-pass-findings.md` when it arrives.
   Fix the must-fix findings, and the should-fix findings whose fix is small
   and certain. A finding that departs from a decision goes to the owner
   questions, and the draft keeps its reading.
3. Set each file's status to `in review` in `docs/specs/README.md`. Commit.
4. Present the specification and the owner questions above. On approval, set
   status to `approved`, and log any decision the owner makes with the
   `change-decision` skill.
5. Then use the `start-milestone` skill for M0.
