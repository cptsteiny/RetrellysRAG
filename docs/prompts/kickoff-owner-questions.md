# Kickoff: the owner's questions on the specification

Use this prompt to start a new session. The specification (`docs/specs/`, 17 files)
is written, reviewed and fixed; every file's status is `in review`. What stands
between it and approval is 49 questions only the project owner can settle. This
session walks the owner through them, group by group, and carries each answer into
the decision log and the specs. Then the owner approves the specification and
milestone M0 starts.

The previous phase is recorded in `docs/prompts/kickoff-finish-specs.md` (how the
specs were written) and `docs/prompts/review-pass-findings.md` (every review
finding and what was done about it). Read them only when a question needs that
history.

## Start here

1. Read `CLAUDE.md`, `docs/README.md`, `docs/specs/README.md`, and the whole of
   `docs/decisions/decision-log.md` (D-001 to D-100; the next entry is D-101). Run
   `git status` and `git log --oneline -10`, and `uv --version` (uv runs the checks
   below). Development moved to an Apple Silicon Mac on 2026-11-19:
   `docs/prompts/macos-move-audit.md` records what that changes, and questions 45 to
   49 come from it.
2. Read the tracker below. Resume at the first group whose questions are not all
   `carried through`. If a group is part done, resume at its first question that is
   not `answered`.
3. Tell the owner, in a few lines: how many groups and questions are left, that
   each group takes one round of questions, that every answer is saved as it
   comes, and that they can stop at any point and resume in a later session.
4. Work through the groups in the order of the group plan, using the procedure
   below for each.

## Rules for this session

- **The owner decides.** Never answer a question on the owner's behalf, and never
  treat the drafts' current reading as decided. Until a question is answered, the
  specs keep their current text.
- **Always recommend.** Every question is presented with a recommendation and the
  reasons for it, even where the owner must supply a fact (for example a name):
  then recommend what to supply or how to decide it.
- **Decisions are binding and append-only** (CLAUDE.md rule 1). Log decisions with
  the `change-decision` skill: the walk-through below does its steps 1 to 3, the
  owner's answer replaces its wait, and its steps 4 to 6 record and carry through.
  Only log what the owner agreed to. Never edit an existing entry.
- **Check facts yourself** (CLAUDE.md rule 4). Research is web-only. Do not install
  anything, download models or datasets, or run benchmarks without asking first
  and stating time and disk (rule 8).
- **Sub-agents:** at most two in flight. `researcher` (Sonnet) for sourced research;
  `spec-writer` (Sonnet, high effort) for a spec change too large to edit by hand;
  `spec-reviewer` for a check after a large change. Every agent's output goes to a
  file in the repo. After a usage limit, resume a stopped agent with a message;
  do not start a duplicate.
- **Commit locally** after each group, and after anything that would be costly to
  lose. Do not push: under D-044 every push is asked for, and the remote does not
  exist yet. End commit messages with the attribution line the session's
  instructions give.
- **Privacy** (rule 10): no personal names, email addresses or local user paths in
  committed files or in research queries. If the owner answers question 1 or 2
  with a person's name, ask whether it may be committed before writing it.
- **Plain language** for the owner: short sentences, no internal shorthand, IDs in
  brackets only where they help the owner check the spec.

## The walk-through, one group at a time

### Step 1: re-audit each question of the group

The question texts below were written while the specs were drafted and reviewed
(2026-11-14 to 2026-11-19). The specs changed after many of them were written, so
the text below is a lead, not the truth. For each question:

1. Read every spec text the question cites, as it is now: the open point, the
   requirements, the milestone rows of spec 16. Search the specs for the topic as
   well, because related text may sit elsewhere.
2. Read the decision-log entries it touches. Note whether the current spec text
   follows a decision, reads it one way among several, or departs from it.
3. Check whether the question is still open. A later fix may have settled it in
   part (the tracker's audit notes list what is known). Check its overlap with the
   other questions the notes name, and whether two questions describe the same
   behaviour differently.
4. List, for each realistic option, which specs and requirements would change, and
   which milestone the change lands in.
5. Write one line per question into the tracker's audit notes: what changed since
   the question was written, and the status `audited`. Commit at the end of the
   step if the group is large.

### Step 2: decide whether research is warranted, and do it

Research is warranted when the recommendation would otherwise rest on memory or
assumption about something outside the repository: a licence and its obligations,
a legal question, a price, the behaviour of Claude Code, the MCP protocol or
another host, a package's availability, or published evidence for a method or a
threshold. It is not warranted for a question of internal consistency, which the
specs answer.

1. Read `docs/research/` first: reports 01 to 08 may already answer it.
2. A single fact (one licence, one documentation page) may be checked in the
   session with a web fetch. Record the fact, its source URL and the date in the
   tracker's audit notes, and later in the spec that uses it.
3. A question that needs several sources, a survey or judgement goes to the
   `researcher` agent: one brief per group, web only, generic search terms (no
   project name), a time target of about 20 minutes, written to
   `docs/research/NN-<topic>.md` with the next free number (09 onward). Read the
   report before presenting.
4. The group plan lists leads where research may be warranted. They are leads, not
   instructions: decide during the re-audit, and add research the plan does not
   foresee when the re-audit shows a need.

### Step 3: present the group

In the chat, before asking:

1. One short paragraph: what the group is about and why it matters now (the
   earliest milestone it affects).
2. For each question, in this shape:
   - **The question**, restated in plain words from the current spec, not copied
     from the text below.
   - **What the spec does now**, with the requirement or open-point references.
   - **What the decision log says.**
   - **Options**, two to four, each with what it changes and what it costs. Include
     "keep the current reading" when the spec has one.
   - **Recommendation**, always, with the reasons, the main risk, and how sure you
     are. Name the research it rests on, if any.

Then ask with the AskUserQuestion tool: at most four questions per call, two to four
options per question, the recommended option first with "(Recommended)" in its
label. The dialog may hide the chat text, so each question in the dialog must stand
on its own: name the topic and the stake in the question itself. Use the option
`preview` only to compare concrete text (a sentence, a config snippet). A question
with sub-parts (a), (b), (c) may be asked as one question with combined options
when the parts go together, or split into separate questions when they do not.
Questions the group plan marks "one by one" are asked in their own call.

### Step 4: record the answers at once

As soon as the owner answers: set each question's tracker status to `answered`,
write the answer in a few words, and commit the kickoff file. A usage limit must
never lose an answer. If an answer raises a new question, add it to the end of the
question list with the next number and the status `open`, and ask it in the
current group if it belongs there.

### Step 5: carry the group through

1. Log the decisions with the `change-decision` skill (its steps 4 to 6): one entry
   per question, or one per set of sub-parts that only make sense together. An
   answer that confirms the drafts' reading is still a decision and is logged. A
   pure fact with no design choice (the copyright line) needs no entry: update the
   file it lives in.
2. Update every affected spec: requirement text, the open point (mark it "Settled
   by D-NNN"), the header's "Implements decisions", "Last changed", and spec 16's
   map when a milestone moves. For a large change, dispatch `spec-writer` with the
   decision and the list of requirements to change, and have it write a short
   report of what it changed; merge and delete the report.
3. Run both checks (below). Both must pass.
4. Set the tracker status to `carried through` with the decision numbers, commit the
   log, the specs and the kickoff together, and tell the owner in two or three
   lines what changed.

## After the last group

1. Re-read the tracker: every question `carried through`, no open point in any spec
   that names an owner question still open. Run both checks.
2. Present a short summary: the decisions made (numbers and one line each), the
   specs that changed, and anything left open on purpose for the milestone plans
   (keys for spec 03's parser heuristics, M1; spec 02's platform claims, M0; the
   measurements each spec lists under its open points; the technical items of
   `docs/prompts/macos-move-audit.md` section 4).
3. Ask the owner to approve the specification. On approval, set every status to
   `approved` in `docs/specs/README.md` and in each file's header, commit, and
   then run the `start-milestone` skill for M0. If the owner wants changes first,
   make them and ask again.

## The two checks

Both checks are one Python script: the block in spec 16 section 11.1 (RDM-006). It
uses only the standard library and runs on macOS, Linux and Windows. After every
change to a spec, save the block to a scratch file and run it from the repository
root with `uv run --no-project --python 3.13 <file>`. It exits with status 1 when
either check finds a problem.

**Mechanical check** (its first lines of output): every requirement ID defined
once, every reference defined. It must report no duplicates and `undefined: 0`.
A reference to a range end that is not a defined ID (for example "API-103 to
API-110" when API-103 does not exist) counts as undefined: cite defined IDs, or
write a map range as `API 103-110`.

**Map check** (the rest): every requirement ID sits in exactly one map range, and
the ranges of each prefix cover 001 to 999. It must report `problems: 0`, then the
count per milestone.

Last result, 2026-11-20, after question 50: 1,870 IDs, no duplicates, `undefined: 0`;
392 ranges, `problems: 0`. The PowerShell scripts used until then
gave the same result.

## Group plan

Ordered by the earliest milestone each group affects, so the answers M0 needs come
first. "Leads" are places where research may be warranted; decide during the
re-audit.

| # | Group | Questions | Earliest milestone | How to ask | Leads for research |
|---|---|---|---|---|---|
| 1 | Licences, provenance, distribution and platforms | 24, 14, 2, 22, 45, 49 | M0 (the licence gate of RDM-104; the systems of RDM-102) and before M1 ships | 24 and 14 together; 2 and 22 one by one (the owner supplies facts); 45 and 49 together | MPL-2.0 obligations for an unmodified dependency installed from a package index; licences of the transitive dependencies of the planned base install (Anthropic and OpenAI SDKs, `fastembed`, `onnxruntime`, `model2vec`, `tokenizers`, `httpx`); the status of model weights trained on CC BY-SA data (research 08 left it open); package-name availability on the package index; how a Claude Code plugin is listed in a marketplace; whether Claude Code installs or expects `uv`; wheel coverage of the base install on macOS arm64 and Linux for Python 3.12 and 3.13, and the minimum macOS those wheels need (research 03's dry run covered Windows x64 on Python 3.14 only); the cores and memory of hosted CI runners for a private repository |
| 2 | Storage and background work | 31, 13, 48 | M0 | 31 and 13 together; 48 on its own | Published measurements of float16 vector storage on retrieval quality; SQLite write contention with several processes (check research 04 first); where current macOS sync clients mount their folders, whether iCloud's Desktop and Documents sync can be detected cheaply, and the file-system type names `psutil` reports on macOS |
| 2b | Apple Silicon runtime | 46 | M1 (hardware detection and the default embedder) | one by one | ONNX builds of Qwen3-Embedding-0.6B and Qwen3-Reranker-0.6B and their speed on Apple CPUs; the state of MLX and of torch's MPS device for embedding and reranking from Python |
| 3 | Approvals and pre-approval | 21, 15, 16, 38, 41 (b) | M1 | 21 one by one; the rest together | How Claude Code treats a tool flagged for approval on every call, and whether a user can allow it permanently (research 06 first) |
| 4 | Privacy, the cloud permission and security | 18, 19, 39, 43 (a) and (c), 20, 1 | M1 to M4 | 18 and 19 together; 39, 43 (a), 43 (c) and 20 together; 1 one by one | Release-signing key custody and rotation practice for a small open-source project; evidence on detecting corpus poisoning (research 05, 5.5 first); whether a process can tell a pseudo-terminal from a person; which environment variables the Anthropic and OpenAI Python SDKs read |
| 5 | Corpora, subscriptions and configuration layers | 5, 6, 33, 43 (b) and (d) | M1 | together, two calls | None expected |
| 6 | Tools, command line and plugin surface | 10, 17, 40, 42 (b) | M1 | together | Whether other MCP hosts support elicitation; whether Claude Code skills can stand in for slash commands (research 06 first) |
| 7 | Ingestion | 4, 23, 47 | M1 | together (47 is related to 4) | None expected |
| 8 | Query pipeline and the evidence package | 8, 9, 29, 34 | M1 and M2 | together | None expected |
| 9 | Evaluation | 11, 12, 35 (c), 42 (a) and (c) | M1 to M3 | together | Evidence on interleaving and on noise margins for "not worse" tests (research 05 first) |
| 10 | Conflicts and rulings | 25, 26, 27, 41 (a) | M2 | together | None expected (research 02 covers conflict types) |
| 11 | Tiers, escalation and roadmap placement | 30, 44, 7, 28, 35 (a) and (b) | M2 to M5 | 30 and 44 together; 7, 28 and 35 together | None expected (research 05 covers escalation) |
| 12 | Models | 3, 37 | M3 and M4 | together | None expected |
| 13 | Consent and spending | 32, 36 | M4 | together | None expected |

Questions 35, 41, 42 and 43 have sub-parts in different groups: each part is asked,
answered and logged in its own group, and the tracker marks the question
`carried through` when every part is.

## Tracker

Status values: `open`, `audited`, `answered`, `carried through`. The audit notes
hold what is already known; the re-audit adds to them.

| Q | Group | Status | Answer and decision | Audit notes |
|---|---|---|---|---|
| 1 | 4 | carried through | (a) PyPI trusted publishing with attestations for releases; catalog signed by hand with an offline Ed25519 key held by the maintainer plus an offline backup key; version and expiry in the signed data (2026-11-20). D-065. | Spec 15 open point 6 and spec 09 open point 4. Needed before the online catalog ships (M3). Re-audit 2026-11-20: MOD-106 already specifies an Ed25519 manifest signature, a current and a next key and a revocation list in `security/release_keys.toml`, and a rising serial; custody and rotation are open (spec 09 open point 4), and SEC-306 leaves release signing and trusted publishing open (spec 15 open point 6). D-047 puts releases on PyPI from the then public repository. Research 12 section 1. |
| 2 | 1 | carried through | Keep "The RetrellysRAG authors" (2026-11-20). A fact, no log entry; `NOTICE` already says it. | The line sits in `NOTICE` at the repository root ("The RetrellysRAG authors"). No spec text depends on it. Re-audit 2026-11-20: unchanged; `LICENSE` is the plain Apache-2.0 text. A personal name would conflict with CLAUDE.md rule 10 unless the owner allows it. |
| 3 | 12 | carried through | Keep `query_assist` with the high-volume default (2026-11-20). D-096. | Written early. `query_assist` now exists in master section 7; MOD-034 says it cannot go to host-delegated work. Check what is still undecided. Re-audit 2026-11-20: the role exists in master section 7 and spec 09 (default the high-volume model, D-035) and MOD-034 keeps it off host-delegated work; no decision records it. What remains is to confirm the role and its default. |
| 4 | 7 | carried through | Confirmed (ING-011, ING-012, ING-014) (2026-11-20). D-075. | ING-011, ING-014. Check whether spec 03 still lists it as open. Re-audit 2026-11-20: spec 03 no longer lists it as open; ING-011, ING-012 (first-declared root owns a shared file) and ING-014 (`ING_ROOT_NAME_FIXED`) carry the reading. A confirmation; question 47 refines its case and Unicode rules. |
| 5 | 5 | carried through | (a) Keep the cap (COR-122) (2026-11-20). D-066. | COR-122. Re-audit 2026-11-20: unchanged (COR-122, spec 07 open point 7); cap applies to `high` only and never removes a claim. |
| 6 | 5 | carried through | Confirmed: access rules only via `config` or the CLI; old name kept as alias; at most one linked group (2026-11-20). D-067. | Says the cloud permission resets to `unset` on import; question 33 (c) says an import that replaces a corpus keeps it. Check COR-064, OPS-134 and spec 15 section 9 and make the two agree before asking. Re-audit 2026-11-20: the import part is stale. COR-064 and OPS-134 now agree with 33 (c): an import that creates a corpus starts `unset`, one that replaces keeps the stored value; SEC-177's last sentence reads too broadly and is aligned when 33 (c) is carried through. Still to confirm: access rules changed only through `config` or the CLI, a renamed corpus keeps its old name as an alias, a corpus in at most one linked group. |
| 7 | 11 | carried through | (a) Keep the reading: standing budgets and manual `tier_set` (2026-11-20). D-091. | Spec 06 open point 6. Related to 28 and 35. Re-audit 2026-11-20: unchanged (spec 06 open point 6; OPS-038 forbids a standing budget covering a tier change). |
| 8 | 8 | carried through | (a) `deep` allows, not forces (2026-11-20). D-078. | Spec 05 open point 5. Related to 34 (b) and 9. Re-audit 2026-11-20: unchanged (spec 05 open point 5, QRY-097: a caller can name steps). |
| 9 | 8 | carried through | Confirmed (2026-11-20). D-079. | Spec 05 open point 6. Related to 34 (c). Spec 16 open point 8 places it in M1 (QRY-071, QRY-080). Re-audit 2026-11-20: unchanged (spec 05 open point 6; QRY-071 logs raw values, QRY-080 confidence `strong` or `none`). |
| 10 | 6 | carried through | (a) Keep CLI-only (2026-11-20). D-071. | Spec 13 open point 9. 42 (b) adds a dataset-fetch command to this list; 40 (b) concerns skills as slash commands. Re-audit 2026-11-20: spec 13 open point 9 lists the near-duplicate report, `clean`, `audit`, `budget`, `originals restore`, `uninstall-data`; spec 07 section 10 adds defining a named profile; 42 (b) would add a dataset fetch. In Claude Code an agent can run the read-only ones through the Bash tool (`bin/` on its PATH; PLG-323 wraps output); gated ones refuse there. |
| 11 | 9 | carried through | (a) 0.05 `[CAL]` (2026-11-20). D-082. | EVL-095. The question says M3; spec 16 open point 8 puts the margin in M1 (EVL-095) and its use in M3 (MOD-158). Re-audit 2026-11-20: unchanged (EVL-095 0.02; spec 14 open point 5: about 860 queries at `sd_d` 0.3, about 140 at 0.05; `sd_d` itself unmeasured, open point 3). A starting value `[CAL]` either way; no research needed for the arithmetic. |
| 12 | 9 | carried through | (a) Keep, off by default (2026-11-20). D-083. | Spec 14 section 4.3. EVL-054 (the interleaving hook for spec 05) was added after the question; related to 35 (c). Re-audit 2026-11-20: EVL-050 to EVL-054 (off by default, notice `EVL_INTERLEAVE_ACTIVE`, the spec 05 hook); spec 14 open point 1. Research 05 (section 3): about 85 non-tied queries detect a 65/35 win rate, from click-log evidence not this setting. |
| 13 | 2 | carried through | (a) float16 stays the default, with a safeguard for non-finite vectors (2026-11-20). D-051. | STO-100. Re-audit 2026-11-20: unchanged; `data.vectors.db_dtype` already lets a user pick `float32`. Research 04 measured only search speed over float16 (convert once; STO-100 does), not retrieval quality; research 10 part A looks for quality evidence. Affects M0 (STO-100) only. |
| 14 | 1 | carried through | Keep the default, disclose; legal review before commercial use (2026-11-20). D-046. | Spec 09 section 2.1 and open point 1; research 08. Related to 24. Re-audit 2026-11-20: unchanged. The plugin never ships weights (D-034); MOD-172 shows the training-data note at selection and download; the default fails `strict` (MOD-173, MOD-175); spec 16 lists it as a risk. Research 09 section 3 checks what Creative Commons says on weights. |
| 15 | 3 | carried through | (a) Server-side confirmation for conditional tools confirmed; `snapshot` `delete` and `export_corpus` `overwrite` become gated actions; `sync` removals and `unlink` stay ungated (2026-11-20). D-055. | Spec 10 open points 1 and 4; re-read API-090 to API-098 as revised on 2026-11-18. Re-audit 2026-11-20: MST-131 and API-091 settle the conditional-rule mechanism; API-093 already marks `sync` and `export_corpus` `overwrite` destructive (annotation only). Still open: whether `snapshot` `delete` and `export_corpus` `overwrite` become gated actions (master catalog, API-091, spec 13), and confirmation that server-side elicitation for conditional tools meets D-026 and D-038. No research needed: the server never relies on the host flag (API-098). |
| 16 | 3 | carried through | (a) Conditional: approval for `assign`, `embed_switch_start`, `embed_switch_confirm`, `rollback`, `download`; none for `draft`, `gate`, `embed_switch_cancel` (2026-11-20). D-056. | Spec 10 open point 6; spec 11 open point 6 (a scout run of 20 drafts asks 20 times). Re-audit 2026-11-20: `model_assign` actions are `assign`, `embed_switch_start`, `embed_switch_confirm`, `embed_switch_cancel`, `rollback`, `draft`, `download`, `gate` (spec 09 section 17). A conditional rule changes the master catalog row, MOD-150, API-090/API-091 and spec 11 open point 6. |
| 17 | 6 | carried through | (b) A third toolset `work` with `work_next` and `work_submit` (2026-11-20). D-072. | Spec 10 open point 10; spec 11 open point 3. Re-audit 2026-11-20: unchanged (spec 10 open point 10, spec 11 open point 3; PLG-054). D-054 now keeps destructive actions out of pre-approval, which does not change the trade-off. |
| 18 | 4 | carried through | (a) Confirmed: all corpus content including images; query-only calls refused for `local_only`, not asked while `unset` (2026-11-20). D-059. | Spec 15 open point 1. Re-audit 2026-11-20: unchanged. SEC-170 to SEC-179 apply the permission to all corpus content (figure images included); query-only calls refused for `local_only`, not asked for `unset` (QRY-022). No research needed. |
| 19 | 4 | carried through | (a) Confirmed: `approve --deny` records `local_only`; `privacy.cloud_policy = never` (2026-11-20). D-060. | Spec 15 open point 2. `privacy.cloud_policy` (SEC-178) is M4 in spec 16. Re-audit 2026-11-20: unchanged. `approve --deny` records `local_only` (OPS-088, spec 15 9.2 step 8); `privacy.cloud_policy = never` (SEC-178, M4) is a restriction only. |
| 20 | 4 | carried through | (a) Leave out; known limit, revisit once M3's query log exists (2026-11-20). D-064. | Spec 15 open point 10. Not planned in spec 16 until decided. Re-audit 2026-11-20: unchanged; no spec carries it. Research 05 5.5 cites PoisonedRAG (defences found insufficient); research 12 section 4 checks newer cheap detectors. |
| 21 | 3 | carried through | (b) Destructive tools can never be pre-approved; the list covers only non-destructive gated tools (`tier_set`, `model_assign`, applying a link) (2026-11-20). D-054. | Written before the review. MST-134 now lists more that a pre-approval never covers (the cloud permission, exports of flagged originals or of text with secrets, `config` writes, `ruling_save`, `ruling_revoke`); re-read MST-134, OPS-087, SEC-198 and CFG-204 and restate the question. Re-audit 2026-11-20: restated. MST-134 and OPS-087 let `data.approvals.preapproved_tools` name any gated tool except `config`, `ruling_save`, `ruling_revoke`; never covered: cloud permission, flagged or secret-bearing exports. Destructive tools (`corpus_delete`, `document_remove`, `originals_purge`, `snapshot` restore, `import_corpus` replace, `query_log` purge) can be pre-approved. No decision mentions pre-approval: D-026 and D-038 say approval on every call, so the mechanism itself is a reading beyond the log. Options touch MST-134, OPS-034, OPS-038, OPS-087, API-098, CFG key text. |
| 22 | 1 | carried through | PyPI, package `retrellysrag`, command `retrellys`, `uv` a documented prerequisite; the main repository goes public at the first release (M1) and holds `.claude-plugin/marketplace.json` (2026-11-20). D-047. | Spec 11 open points 5, 8 and 14 (first-start build, distribution, a second environment for the CLI). Needed before M1 ships. Re-audit 2026-11-20: PLG-160 already names the package `retrellysrag`; PLG-161 already says the plugin does not install uv; PLG-162 gives `uv tool install`. Open: the index, the marketplace, and that D-044's remote is private, so a public home for the plugin is needed at release. Names `retrellysrag`, `retrellys`, `retrellys-rag` free on PyPI (JSON API 404, 2026-11-20). Open points 5 and 14 are measurements for M1, not owner choices. |
| 23 | 7 | carried through | Confirmed (a), (b), (c) (2026-11-20). D-076. | Spec 03 open point 3. Re-audit 2026-11-20: unchanged (spec 03 open point 3; ING-001, ING-144, MST-066, section 9.1). Option to amend D-037 instead would need a new entry superseding part of it. |
| 24 | 1 | carried through | Named exception: MPL-2.0 for unmodified, unvendored, lock-installed packages on an owner-approved list (`certifi`, `tqdm`); widen the allow-list to MIT-CMU, MIT-0, 0BSD, Zlib; SPDX expressions (2026-11-20). D-045. | Spec 03 open point 1, spec 15 open point 13, MOD-252. Covers `certifi` (required by `httpx`) and `tqdm` (required by `fastembed`, MPL-2.0 and MIT, checked 2026-11-18). Blocks the M0 licence gate (RDM-104) as written. Re-audit 2026-11-20: also touches ING-018 (in-house gitignore matcher because `pathspec` is MPL-2.0) and ING-122 (`pathspec`, `ocrmypdf`, `pikepdf` never bundled), ING-121, SEC-301, MST-022, D-009. The plugin installs from the lock (PLG-032) and redistributes no package. Research 09 sections 1 and 2 check MPL obligations and the whole transitive tree. |
| 25 | 10 | carried through | (a) Passage hash (CFL-138) (2026-11-20). D-087. | Spec 08 open point 7. Re-audit 2026-11-20: unchanged (CFL-138, spec 08 open point 7). |
| 26 | 10 | carried through | (b) Keep `strict`; claims that lost only on trust tier stay in the ranked evidence (2026-11-20). D-088. | Spec 08 open point 8. Related to 43 (b), a project file loosening `strict`. Re-audit 2026-11-20: unchanged (CFL-160 to CFL-163, QRY-128); D-069 now stops a project file from loosening a corpus's `strict`. |
| 27 | 10 | carried through | Keep `intra_document` (2026-11-20). D-089. | Master open point 1; spec 08 open point 9. Re-audit 2026-11-20: unchanged (master open point 1, spec 08 open point 9, section 8.4). |
| 28 | 11 | carried through | (c) Ask above a time limit, as one general rule in master 6.3 for every `cpu-heavy` job (2026-11-20). D-092. | Master open point 2; spec 06. Related to 7 and 35. Re-audit 2026-11-20: unchanged (ESC-081, master open point 2). Option (c) needs a time bar; question 36 (group 13) asks the same for any long `cpu-heavy` run, so one rule in master 6.3 could serve both. |
| 29 | 8 | carried through | Confirmed (2026-11-20). D-080. | Master open point 3. Re-audit 2026-11-20: unchanged (master open point 3; QRY-124, MST-085). |
| 30 | 11 | carried through | (a) T0 selectable from M2 (2026-11-20). D-093. | Spec 16 open point 4. Related to 44. Re-audit 2026-11-20: unchanged (spec 16 open point 4; COR-010, `tier_set` in M2). |
| 31 | 2 | carried through | (b) Per-corpus leases plus a machine-wide cap `data.worker.max_cpu_heavy_jobs` (default 1), slot lock files; refines D-029 (2026-11-20). D-050. | Spec 02 open point 11. The lease design is M0. Re-audit 2026-11-20: unchanged; `data.worker.max_running_jobs` (1) limits one corpus only. Option (b) changes STO-161 (claim), section 12, the key table and spec 12; MST-032 stays. Implementation note for (b): N slot lock files in the data home, released by the OS when a process dies, avoid the crashed-counter failure the open point names. |
| 32 | 13 | carried through | (c) A standing budget set by a person may also cover eager hand-offs of newly ingested chunks (2026-11-20). D-098. | Spec 04 open point 11. Related to 36. |
| 33 | 5 | carried through | Confirmed (a), (b), (c) (2026-11-20). D-068. | Spec 07 open points 10 and 11. (b) is followed by spec 10 (API-124) until decided. See the note on 6. Re-audit 2026-11-20: unchanged (spec 07 open points 10 and 11; API-124 follows (b)); (c) matches COR-064 and OPS-134. |
| 34 | 8 | carried through | Confirm (a) to (c); (d) `conflicts.top_n` default 12 (2026-11-20). D-081. | Spec 05 open points 10 and 12. (d) raising `conflicts.top_n` to 12 has not been applied. Re-audit 2026-11-20: (a) spec 05 open point 10 (QRY-055), (b) open point 12 (QRY-045, CFL-043), (c) QRY-080, (d) `conflicts.top_n` still 10 (CFL-001, spec 08 and 12 key tables) while the first page analyses `result_size` 8 plus slack 4; `pair_cap` 20 bounds the extra work. |
| 35 | 11 and 9 | carried through | (a) and (b) carried through: confirmed as drafted (2026-11-20), D-094. (c) carried through: leave, report the shortfall, revisit after M3's first calibration (2026-11-20), D-084. (a), (b) open. | Spec 06 open points 13 and 14. (a) and (b) in group 11; (c), trial evidence at 5 % sampling, in group 9 with 11, 12 and 42. |
| 36 | 13 | carried through | Settled by D-092's general rule; no refusal on `cpu` (2026-11-20). D-099. | Spec 09 open point 5. Option (b) needs a master spec change (section 6.3). |
| 37 | 12 | carried through | Confirmed (a) and (b) (2026-11-20). D-097. | Spec 09 open points 6 and 7. Re-audit 2026-11-20: unchanged (spec 09 open points 6 and 7; MOD-158, MOD-034). D-082's 0.05 margin makes the `upgrade` check pass more often, which matters for (a). |
| 38 | 3 | carried through | (a) Keep the per-agent view (OPS-085) (2026-11-20). D-057. | Spec 10 open point 19. OPS-085 now separates agents from the CLI and the session-start hook, which see every request. Re-audit 2026-11-20: OPS-085 now also gives the CLI and the session-start hook every request; API-004 calls it a view. Unchanged otherwise. |
| 39 | 4 | carried through | (a) Key `privacy.cli.envelope` (`auto`, `always`); `auto` also wraps when a documented agent variable (`CLAUDECODE`, `GEMINI_CLI`) is set (2026-11-20). D-061. | Spec 15 open point 14; spec 11 PLG-323. Re-audit 2026-11-20: SEC-022 and PLG-323 accept the limit for now. Research 12 section 2 checks whether agents' terminals are detectable. |
| 40 | 6 | carried through | Confirmed (a), (b), (c) (2026-11-20). D-073. | Spec 11 open point 19. Re-audit 2026-11-20: (b) verified in the Claude Code documentation (code.claude.com/docs/en/skills, read 2026-11-20): a plugin skill is invoked as `/plugin-name:skill-name`, and "custom commands have been merged into skills"; `commands/` still works as the older format. |
| 41 | 10 and 3 | carried through | (a) carried through: one confirmation of the whole set at import, never pre-approvable (2026-11-20), D-090. Re-audit 2026-11-20: OPS-134 imports corpus-scope rulings active at once; option (c) makes `import_corpus` a gated action when the bundle carries rulings, never pre-approvable (D-054 excludes rulings). (b) carried through: as written, a denial cancels, an expiry leaves the job paused (2026-11-20), D-058. (a) open. | Spec 13 open points 12 and 13. (a) in group 10; (b) in group 3. Re-audit of (b) 2026-11-20: OPS-089 as written (denial cancels; expiry leaves `paused`, `resume` asks again). |
| 42 | 9 and 6 | carried through | (a) carried through: an evaluation run pauses and asks again past its approved cost, like a bake-off, D-085. (c) carried through: confirmed, D-086 (2026-11-20). (b) carried through: CLI command `retrellys eval fetch <dataset>` (PLG-273), manifest `security/datasets.toml` (2026-11-20), D-074. (a), (c) open. | Spec 14 open points 10 to 12. (a) and (c) in group 9; (b) in group 6 with 10. Spec 16 notes EVL-121 (M2) cannot be tested until (b) is settled. Re-audit of (b) 2026-11-20: spec 14 open point 10 unchanged; recommendation (a) CLI command plus manifest file. |
| 43 | 4 and 5 | carried through | (a) carried through: refuse until the file parses (CFG-119 as drafted), D-062. (c) carried through: the adapter passes the endpoint explicitly (MOD-046), D-063 (2026-11-20). (b) carried through: the project value applies only when the corpus layer holds none, D-069. (d) carried through: confirmed, D-070 (2026-11-20). | Spec 12 open points 15 to 17. (a) and (c) in group 4; (b) and (d) in group 5. (a) departs from MST-102. Re-audit of (a) and (c) 2026-11-20: (a) CFG-119 refuses `search` while access rules are unreadable (spec 12 open point 16); (c) CFG-050 item 3 accepts the variables the Anthropic SDK reads (open point 15); research 12 section 3 lists them. |
| 44 | 11 | carried through | Confirmed (a), (b), (c) (2026-11-20). D-095. | Spec 16 open points 9, 10 and 14. Related to 30. Re-audit 2026-11-20: unchanged (spec 16 open points 9, 10, 14; COR-087, ING-180, spec 05 sections 19 and 20). |
| 45 | 1 | carried through | (a) Apple Silicon only, macOS 14 or later; baseline time bounds on Windows and Linux; on macOS the CI runner plus one by-hand run at `apple`; `cpu` path tested by forcing the profile with 4 threads (2026-11-20). D-048. | From the macOS audit (section 3). MST-050, RDM-102, RDM-110. Related to 49. Re-audit 2026-11-20: unchanged; the minimum macOS depends on wheel tags (research 09 section 5). |
| 46 | 2b | carried through | (a) ONNX Runtime on the CPU for `apple` in M1; Apple GPU acceleration deferred, but placed explicitly in a milestone with its own requirement so it is not forgotten (2026-11-20). D-053; MOD-055 and RDM-134 in M3. | From the macOS audit (section 3). MOD-053, spec 09 section 2.1, MOD-252; option (a) needs a log entry on D-004. Re-audit 2026-11-20: unchanged. The same gap exists for the GPU profiles (MOD-053 names no runtime there either; `torch` is an extra), outside this question. Research 11 checks ONNX builds of the Qwen3 models and the Apple runtimes. |
| 47 | 7 | carried through | (a) Always NFC; a per-root case flag probed at creation and carried in exports (2026-11-20). D-077. | From the macOS audit (section 3). ING-011, ING-014; spec 01 `canonical_uri`; spec 13 import. Raised in the review of spec 03 ("Notes") and left open. Related to 4. Re-audit 2026-11-20: ING-011 still folds case on Windows only and does not normalize Unicode. (a) changes ING-011, ING-014, spec 01 `canonical_uri`, the root record (spec 03 3.1) and spec 13's export of roots. |
| 48 | 2 | carried through | (a) Resolve symlinks; refuse `~/Library/CloudStorage/`, `~/Library/Mobile Documents/`, `webdav`, `*fuse*` and an evicted database file; warn for `~/Desktop`, `~/Documents` and unknown types (2026-11-20). D-052. | From the macOS audit (section 3). STO-013; spec 02 open point 10 (a). Re-audit 2026-11-20: STO-013 unchanged; D-048 limits macOS to 14 or later. Research 10 part B checks the paths, iCloud detection and type names. |
| 49 | 1 | carried through | (b) Keep the by-hand run on a rented 4 vCPU, 16 GB cloud machine for Windows and Linux; macOS per question 45 (2026-11-20). D-049. | Follows D-044 (the reference laptop is retired). RDM-110's run by hand. Related to 45. Re-audit 2026-11-20: RDM-110 unchanged; whether hosted runners of a private repository are 4-core, 16 GB (T6) decides whether they can stand for the baseline at all (research 09 section 6). |
| 50 | 13 | carried through | (b) The server records its environment's location in the data home and the launcher reuses it (2026-11-20). D-100; PLG-037. | Found in the final sweep, 2026-11-20: spec 11 open point 14 (a CLI run through the Bash tool has no plugin variables, so `retrellys doctor` from the setup skill builds a second environment under `<data home>/cache/`). Not one of questions 1 to 49; filed under question 22's audit as a measurement, but the text asks the owner. |

## The questions

The numbers are fixed: the specs cite them as "owner question N" or "kickoff
question N", and spec 16 open point 8 lists those that move milestone content. A
new question takes the next number (50 onward). The texts are as written during
drafting and review, from 2026-11-14 to 2026-11-19: re-audit each one (step 1)
before presenting it, and present it in your own words from the current spec.
Questions 45 to 49 come from the audit of the move to macOS
(`docs/prompts/macos-move-audit.md`), which holds their full options.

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
    while those SDKs are used (D-035). `fastembed` (Apache-2.0) requires
    `tqdm`, which is MPL-2.0 and MIT (checked 2026-11-18), so the same
    question covers it. D-009 allows MIT, Apache and BSD for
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

36. **A long local bulk run starts unasked** (spec 09 open point 5). Master
    6.3 makes a local run `cpu-heavy`: the user is told with an estimate and
    may defer, but is not asked. On the `cpu` profile a local LLM bulk run
    can take days (MOD-004). Options: (a) keep master 6.3; (b) add to master
    6.3 that a `cpu-heavy` estimate above a stated time asks first; (c)
    refuse local bulk runs on `cpu`, against D-033's "does not refuse".
    Recommendation: (b), with the time as a `[CAL]` key.

37. **Two readings in spec 09** (its open points 6 and 7). (a) With
    `models.embed.backfill = upgrade` a stronger embedder is built in the
    background and swapped in when its check passes, the written setting
    counting as the approval D-028 (5) asks for (audited). Alternatives:
    remove `upgrade`, or let `upgrade` build and make the swap a pending
    approval. (b) `vision` cannot go to host-delegated work, because a work
    item carries text only. Recommendation: confirm both.

38. **Approval requests shown per agent** (spec 10 open point 19). OPS-085
    shows each agent only its own pending approval requests in `status`,
    while API-004 and COR-103 say identity never affects access. Spec 10
    treats OPS-085 as a view filter, not an access rule, because identity
    is self-reported. Options: (a) keep it; (b) show every request to every
    agent. Recommendation: (a), since it limits what a confused agent sees.
    Spec 10 also follows the recommendation of question 33 (b) for a hidden
    id through `corpus_create` (API-124).

39. **The CLI envelope at a pseudo-terminal** (spec 15 open point 14; spec
    11 PLG-323). The CLI wraps document text in the envelope when its output
    is not a terminal or `--json` is given. An agent that runs the CLI
    through a pseudo-terminal looks like a person and gets unwrapped text.
    Options: (a) a key `privacy.cli.envelope` (`auto` default, `always`);
    (b) always wrap, markers visible to a person; (c) accept the limit.
    Recommendation: (a).

40. **Readings of D-001 and D-038 in spec 11** (its open point 19). (a) The
    setup prompts `toolsets`, `profile` and `extras` go beyond D-038's list
    (data home, API key, default provider). (b) Skills serve as D-001's slash
    commands; the plugin has no `commands/` directory. (c) The setup skill
    cannot set the data home itself: `data.home` needs a terminal (CFG-203,
    CFG-205), so the skill shows the command and the user runs it.
    Recommendation: confirm all three.

41. **Two points from spec 13** (its open points 12 and 13). (a) Imported
    rulings and D-021: a bundle carries its corpus-scope rulings (CFL-137),
    while D-021 says a ruling is saved only with explicit approval. Options:
    the import call stands for approval; rulings arrive as proposals, each
    needing `ruling_save`; or one confirmation of the whole set at import,
    showing the count. (b) A denied approval cancels the waiting job; an
    expired one leaves it paused, and `resume` asks again. Recommendation:
    (a) one confirmation of the whole set; (b) as written.

42. **Three points from spec 14** (its open points 10 to 12). (a) Past its
    approved cost an evaluation run stops and labels its results partial,
    while a bake-off pauses and asks again (OPS-033, MOD-141). (b) A listed
    dataset is fetched by a CLI command only, with its manifest shipped
    beside `security/endpoints.toml`; this adds one to the operations with
    no MCP tool (question 10). (c) A host-delegated judge is identified by
    its self-reported model name, flagged `self_reported`. Recommendation:
    confirm all three.

43. **Points from spec 12** (its open points 15 to 17). (a) While
    `config.toml` cannot be read, the restrictive keys are held at their
    strict values (fail closed). For access rules that means `search`
    refuses until the file parses, which departs from MST-102 ("a
    configuration problem never fails a query"); the alternative keeps a
    copy of the rules in `registry.db`. (b) A project file's
    `conflicts.resolution` can loosen a corpus's `strict`; options: keep
    spec 07's rule, apply the project value only when the corpus layer has
    none, or let it only tighten. (c) The Anthropic SDK reads its own
    environment, including a base-URL variable that could redirect calls;
    the adapter can set the endpoint itself so the variable has no effect.
    (d) Confirm: a running process keeps the last valid restrictive values;
    enabling a consent key through `config` uses one prompt for both the
    write approval and the consent. Recommendation: (a) refuse now, keep a
    copy later if broken files prove common; (b) project value only when the
    corpus layer has none; (c) the adapter sets the endpoint; (d) confirm.

44. **Milestone placements from the roadmap review** (spec 16 open points 9,
    10 and 14). (a) The optional corpus-card summary (COR-087) arrives in M6
    with the `summarize` role, not M4; the alternative gives `summarize` to
    M4 with the API providers. (b) The authority class at ingestion
    (ING-180) arrives in M2 with conflict resolution; in M1 it is unset.
    (c) Before M3, spec 05 uses stand-ins for the escalation engine's state
    (the stored tier, no notices, every signal trusted). Recommendation:
    confirm all three.

45. **macOS scope, and the baseline on a Mac** (MST-050, RDM-102, RDM-110).
    MST-050 names macOS without a chip or version. RDM-110 asks for a 4-core,
    16 GB machine with no GPU for each system, which no current Mac is, and
    macOS 27 runs on Apple Silicon only. Options: (a) Apple Silicon only, with a
    minimum macOS set in the M0 plan from the wheel tags; on macOS, RDM-110 runs
    on the smallest current Mac (16 GB) at the `apple` profile, and the `cpu`
    path is tested by forcing `hardware.profile = cpu` with 4 threads; (b) Intel
    Macs too, at the `cpu` profile; (c) decide when the M1 plan is written.
    Recommendation: (a).
46. **The runtime of the `apple` profile** (MOD-053, spec 09 section 2.1,
    MOD-252). MOD-053 says bf16 or fp16 on `apple` but names no runtime. The
    `apple` defaults (Qwen3-Embedding-0.6B, Qwen3-Reranker-0.6B) have no runtime
    in the base install, and the development Mac meets this first, in M1.
    Options: (a) on `apple`, the same base runtimes as on `cpu` (ONNX Runtime on
    the CPU); Apple GPU acceleration is researched later and offered as an extra
    through the bake-off, which defers part of D-004 on Apple and needs a log
    entry; (b) torch with the MPS device through the `torch` extra; (c) MLX
    through a new extra. Recommendation: (a): one runtime path in M1,
    wheels-only, and D-033's timing run still picks the embedder.
47. **Source identity across machines** (ING-011, ING-014). `folder:` URIs fold
    case on Windows only and are not Unicode-normalized. APFS is case-insensitive
    by default and macOS may store names decomposed, so a corpus moved between
    Windows, macOS and Linux gets new identities for paths with capitals or
    accents, against ING-014. Options: (a) always NFC, and a per-root case rule
    recorded when the root is created (by probing its file system) and carried
    in exports; (b) always NFC and always fold case, with a rule for two files
    that differ only by case; (c) keep. Recommendation: (a).
48. **Corpus databases in synced folders on macOS** (STO-013). The folder-name
    check misses `~/Library/CloudStorage/<Provider>-<account>` and iCloud's
    Desktop and Documents sync, which syncs `~/Desktop` and `~/Documents` in
    place and can evict files. Options: (a) refuse any path under
    `~/Library/CloudStorage/` or `~/Library/Mobile Documents/`, and on macOS warn
    without refusing for `~/Documents` and `~/Desktop`; (b) also refuse those
    two; (c) names only, as drafted. Recommendation: (a), adding macOS type
    names (`webdav`, the macFUSE names) to the network list, verified at M0.
49. **The release run on a real baseline machine** (RDM-110). RDM-110 lets
    hosted runners stand for the 4-core, 16 GB, no-GPU class, and also asks for
    one run by hand on a real machine of that class per system before release.
    The laptop that was that machine is retired (D-044), and no current Mac is
    of that class (question 45). Options: (a) drop the run by hand, so the
    hosted runners are the release check; (b) keep it, on a rented 4-core,
    16 GB cloud machine for Windows and Linux, with macOS as question 45
    decides; (c) keep it as written and find a machine per system at release
    time. Recommendation: (b). An hour's rental per release is cheap, and it
    catches first-use problems a runner cannot, such as a real host install or
    a host started from the desktop.
50. **A second environment for the CLI** (spec 11 open point 14). A command an
    agent runs through the Bash tool gets no plugin variables, so `retrellys doctor`
    from the setup skill builds a second environment under `<data home>/cache/`, at
    the cost of its time and disk. Options: (a) accept it and measure at M1; (b) the
    server records its environment's path in the data home and the launcher reuses
    it; (c) the skill runs no shell command. Recommendation: (a), then (b) if the
    measured cost is large.
