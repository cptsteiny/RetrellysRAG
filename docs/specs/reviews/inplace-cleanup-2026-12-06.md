# Review: one-time in-place clean-up of the specs (CH-004 to CH-008)

Reviewer: `spec-reviewer`. Date: 2026-12-06. Range: commits 8a0bb14 to 772c678, `docs/specs/`.
Inputs: the decision log, the master spec, `docs/specs/README.md`, the five reports
`docs/plans/reports/process-r5-a.md`, `process-r5-b-spec02.md`, `process-r5-c.md`,
`process-r5-d.md` and `process-r5-citations.md`, `docs/changes.md` rows CH-004 to CH-009, and the
current text of every spec.

## Scope and method

This session had no shell, so I could not run `git diff 8a0bb14 772c678 -- docs/specs`. I worked
from the current text and the five reports. For each carry the reports list, I read the current
text against the decision it cites and against the other specs. For each removed open point, I
checked that the requirement or section the reports name holds the answer: every one in spec 02,
and spot checks across the rest (MOD-005, MOD-034, MOD-158, MOD-160, CFL-117, CFL-138, SEC-022,
SEC-023, SEC-173, SEC-178, SEC-320, PLG-037, PLG-054, PLG-112, TIR-122, TIR-221, TIR-271,
ESC-050, ESC-075, ESC-083, ESC-091, ESC-113, QRY-097, QRY-210, COR-066, API-003, API-091,
API-098, API-124, OPS-016, OPS-135, EVL-050, CFG-046, master 6.3, 8.2 and 8.4). Every remaining
"open point N" citation in the specs names a point that still exists. Each STO-341 to STO-347
row appears once in spec 02, and section 19.1 is gone. Every header reads Last changed
`<date> (CH-NNN)` with a CH row in `docs/changes.md`.

**Limit of this review.** Check 2 ("removed text that held a rule rather than history") could
only be done indirectly: I found no requirement that now lacks a rule the reports say it kept.
Before relying on this review, the coordinator should list the removed lines with
`git diff 8a0bb14 772c678 -- docs/specs | grep '^-' | grep -Ei 'must|never|always|only|refus|reject|fail'`
and confirm that each one is history or reappears in the body.

## Findings, most serious first

### M1. EVL-050 misstates MST-012 (must fix)

The carry says:

> EVL-050 | ... It is the one opt-in exception to MST-012's rule that evaluation never changes a result (D-083).

MST-012 is not a rule about evaluation. Master spec:

> MST-012 | **Merge, never replace.** A higher tier adds candidates that are fused and ranked together with lower-tier results. It never takes over a query. The one exception is opt-in interleaving on sampled queries ... (D-083, EVL-050).

D-083 says the same: "this is the one, opt-in exception to 'merge, never replace' (MST-012)".
The rule that evaluation never changes a response is EVL-041 (shadow runs), which interleaving
does not break: interleaving is not a shadow run (spec 14 section 4.3). As written, the carry
gives a wrong name to a master-spec rule. The CH-006 row repeats the wording ("interleaving as
the one opt-in exception to MST-012"), which is fine on its own.

**Fix.** "It is the one opt-in exception to merge, never replace (MST-012, D-083): a sampled
caller receives the interleaved list, with the notice of EVL-052."

### M2. MOD-005 asks at every estimate when the key is `0`, against D-092 (must fix)

The carry says:

> MOD-005 | ... With an estimate above `budgets.consent.cpu_heavy_ask_minutes` it asks first (master 6.3, D-092); otherwise it starts unless deferred. It is never refused (D-099).

D-092: "`0` turns the question off". Master 6.3: "`0` turns the question off". OPS-465:
"`0` never asks". Read literally, MOD-005 asks before every bulk run when the key is 0, because
any estimate is above 0. That is the opposite of the decision. A test written from MOD-005 alone
would assert the wrong behaviour.

**Fix.** "With an estimate above `budgets.consent.cpu_heavy_ask_minutes` it asks first, unless
the key is `0`, which never asks (master 6.3, D-092); otherwise it starts unless deferred."
See also S8, which concerns the same wording in ESC-081 (not a carry).

### S1. Spec 03 section 6.1: the HTTP-client carry cites the wrong source and is inaccurate (should fix)

> The HTTP client is picked from the dependency lock. It is a client the model-provider SDKs already install: `httpx2` (BSD-3-Clause), which uses `truststore` (MIT) (research 09). An unmodified, unvendored MPL-2.0 package on the owner-approved list (`certifi`, `tqdm`) is allowed; the deny list of ING-122 is unchanged (D-045).

- D-045 decides the MPL-2.0 rule, not the HTTP client. The choice of `httpx2` rests on research 09
  (section 1, item 3, and its open item 7, "Decide whether `httpx` stays listed"), and on the lock.
  The text does not show which decision or settlement first gave this answer. If no decision gave
  it, the sentence is a design choice and not a carry.
- In the current `uv.lock`, `httpx2` is pulled in by `mcp`. The provider SDKs (`anthropic`, `openai`)
  are not in the lock until M4. "the model-provider SDKs already install" is not yet true.
- D-045 (1) also requires "installed from the hashed lock". The sentence leaves that condition out.
  ING-121 and SEC-301 hold the full rule.
- This is a testable statement (the URL fetcher uses `httpx2`) written as prose with no ID.

**Fix.** Make it a requirement, for example: "ING-07x | URL fetching uses `httpx2` (BSD-3-Clause,
with `truststore`, MIT), which the lock already holds through `mcp` and which the provider SDKs
also use (research 09, section 1). No other HTTP client is added." State the MPL-2.0 rule by
citing ING-121 and D-045 instead of restating part of it. If no settlement named `httpx2`, put
the choice in this file's open points or bring it to the owner.

### S2. Spec 02 section 6: the trigram carry states something spec 04 does not say (should fix)

> Spec 04 names the retrieval path that calls `trigram_search`; until it does, `chunk_trgm` is built and kept current and nothing queries it (CH-005).

Spec 04 never mentions `trigram` or `trigram_search`. The first clause reads as a present fact
and is false. "until it does" is a placeholder for an unsettled question: which retriever uses
substring search, and when.

**Fix.** "No retrieval path calls `trigram_search` yet: `chunk_trgm` is built and kept current
when `data.keyword.trigram` is on, and nothing queries it." Then add an open point, in spec 04 or
here with a milestone, asking which retriever calls it.

### S3. Spec 15 section 21: one "already met" claim is not borne out, and the list repeats specs (should fix)

> spec 14 for its evaluation reports under `evals/` (spec 14 already applies the rule to `logs/queries.db`)

Spec 14 never applies SEC-220 to the query log. It lists "file permissions of `logs/queries.db`"
as something it needs from spec 15 (spec 14, 1.1). The database is covered by spec 02, STO-017
("the databases and their `-wal` and `-shm` files"). In the "already met" paragraph, spec 13
appears twice, spec 10 twice and spec 03 twice. That makes the list hard to check.

**Fix.** Replace the parenthetical with "(`logs/queries.db` is created by spec 02, STO-017)". Turn
"Needed from others and already met" into a table with one row per spec and the requirement
that meets each need.

### S4. ESC-050 says more than TIR-221 does (should fix)

> A T5 corpus's T4 comparator runs without LLM-extracted entities and relation edges (TIR-221).

TIR-221 leaves out "relation edges and entities whose only source is `llm`". An entity that NER
also found stays in.

**Fix.** "... runs without relation edges and without entities whose only source is the LLM
(TIR-221)."

### S5. Spec 16, M1 "Delivers" leaves out STO-347 (should fix)

> Spec 02: ... the `[CAL]` benchmarks, storage hardening (STO-341 to STO-346).

The map row `STO 341-349` (M1) and spec 02 section 21 both include STO-347 (D-110): "STO-341 to
STO-347 (sections 2, 4, 11, 12 and 15)". The clean-up reworded this sentence and kept the old
range.

**Fix.** "storage hardening (STO-341 to STO-347)". If the Delivers text is under the RDM-201
snapshot, refresh the snapshot as well.

### S6. Spec 08 keeps two settled open points (should fix)

> 5. Manual authority tags are `source` rules in corpus configuration (CFL-111); the tool catalog has no tool that tags one source. Planned handling: `corpus_configure` (spec 07) adds and removes a `source` rule, so no separate tool is needed.

COR-066 now holds exactly this ("A `source` rule ... is how one source is tagged by hand ... No
separate tagging tool exists"). Spec 07 section 17 and spec 10 section 21 both record it as met.

> 6. ... This spec meets the condition: trust tiers and authority classes are set by the user and used only in conflict resolution, never in ranking (CFL-116).

This point is answered too: the condition is met in the body (CFL-116).

**Fix.** Remove points 5 and 6. Move point 6's IP note next to CFL-116 or the IP register (master
section 12). Change the footer to "Numbers 5 to 9 were used; they are not reused." Add a CH row.
Also add the missing blank line before the footer.

### S7. Spec 16 keeps settled placements as open points, and RDM-141 is stale (should fix)

Open points 6, 7, 11, 12, 13 and 15 state settled placements, not questions. For example: "15.
**Ledger tolerance (RDM-141).** RDM-141 uses 0.01 USD `[CAL]` under the key
`budgets.ledger.tolerance_usd`, which OPS-064 states and spec 12 compiles." RDM-141 still reads
"to be stated by OPS-064; open point 15", which is no longer true. The reports explain why these
were left: `tests/docs/test_roadmap_rules.py` reads items 6 and 7, and the RDM-201 snapshot
hashes RDM-141. Those are good reasons for not changing them in this pass. However, the specs
rule says a deferral needs a home.

**Fix.** Give the follow-up an ID and a milestone: move the parts list of point 6 and the
placements of 7, 11, 12 and 13 into section 11 (map notes), with the roadmap-rules test updated
in the same change. At the next snapshot refresh, rewrite RDM-141 to "key
`budgets.ledger.tolerance_usd`, OPS-064" and remove point 15. Record the follow-up in the M1
kickoff's deferred table with its exit test. Section 14 ("Checks made", rows beginning
"Confirmed") reads as a record of a past check. Consider restating it as the current placement
of each item.

### S8. ESC-081 has the same `0` gap as MOD-005 (should fix; not a carry)

> ESC-081 | ... When the estimate is above `budgets.consent.cpu_heavy_ask_minutes` (D-092), `request_consent` asks first instead ...

The behaviour is right in practice, because `request_consent` (OPS section 4, step 1) applies the
rule. The sentence still misstates the `0` case. OPS section 4, step 1 also writes "`0` means
always", while OPS key table row 465 writes "`0` never asks". Choose one wording.

**Fix.** Use the M2 wording in ESC-081. In OPS section 4, step 1, write "(30 `[CAL]`; `0`
never asks)".

## Checks that passed

| Check | Result |
|---|---|
| Carries against decisions | CFL-117 agrees with D-088 and CFL-160. PLG-112 agrees with D-056 and API-091. SEC-320 agrees with D-064. The NLI row of spec 09 section 11 agrees with D-046 and MOD-172/173. Spec 05 8.1 agrees with D-078 and QRY-097. ESC-113 agrees with D-091. ESC-083 agrees with D-084. Spec 07 3.2 step 1 agrees with D-068 (b) and API-124. The spec 07 section 15 intro agrees with master section 10 (`subscriptions` row) and CFG-041. The exceptions are M1 (EVL-050) and M2 (MOD-005). |
| Spec 02 carries | The section 5 cache rule agrees with STO-076, STO-060 and TIR-234/276. STO-100 agrees with D-051 and spec 09's `normalize` row. STO-111 (no mixed read) agrees with STO-117 and STO-120. STO-342 agrees with acquire steps 4 and 5 and STO-196. STO-343 agrees with STO-111, STO-143 and STO-198. STO-094 and STO-255 agree on substring lookup during a rebuild. STO-346 agrees with STO-253 and STO-271. |
| Other carries | QRY-210's `tool` matches spec 14's `query` record. Spec 06 3.1's record kinds match spec 02 section 21. ESC-091 matches TIR-271. ESC-075 matches TIR-072/073. The spec 12 5.2 thread note matches MOD-054 and spec 02's key row. CFG-046 (`tomlkit`) matches `pyproject.toml`. OPS-016 matches MOD-194. OPS-135 matches MOD-159. The spec 16 "Spec 15 section 22" row matches spec 15 section 22. |
| Removed open points | Every answer location the reports name exists and holds the answer. The exceptions are spec 08 points 5 and 6 (S6) and spec 16's placements (S7), which were never removed. |
| IDs | No ID was lost or duplicated in the spec 02 refile. CH-008 reports `spec_check.py` and `doc_check.py decisions` exiting 0. |
| In-place form | No dated update, addendum or review history in any body. Dates that remain name when a source was read, which is evidence (spec 09 2.1, API-090, PLG-011). Every header reads `<date> (CH-NNN)`, and CH-004 to CH-008 exist. Footers keep removed numbers unused. |

## Verdict

Not ready: 2 must-fix findings

## Audit (coordinator, 2026-12-06)

| Finding | Outcome |
|---|---|
| EVL-050 (must-fix) | Fixed: "the one opt-in exception to "merge, never replace" (MST-012, D-083)" |
| MOD-005 (must-fix) | Fixed: "unless the key is `0`, which never asks" (D-092) |
| ESC-081, OPS section 4 step 1 (`0` gap) | Fixed in both; OPS step 1 no longer says "`0` means always" |
| Spec 03 section 6.1 (`httpx2`, D-045) | Fixed: `httpx2` comes in through `mcp` today; D-045's full MPL-2.0 conditions stated |
| Spec 02 section 6 (`trigram_search` caller) | Fixed: states that no path calls it yet; the question is new open point 22 (P4) |
| Spec 15 section 21 (`logs/queries.db`) | Fixed: points to spec 02 STO-017. The repetition was left alone |
| ESC-050 (LLM-extracted entities) | Fixed to TIR-221's words |
| Spec 16 M1 "Delivers" | Fixed: STO-341 to STO-347 |
| Spec 08 open points 5 and 6 | Point 5 removed (COR-066). Point 6 kept: it states a standing limitation and its basis, not a settled question |
| Spec 16 open points and RDM-141 | Deferred to the P1 close sweep, with a row in the kickoff's deferred findings (a test and the RDM-201 snapshot read them) |

Check 2, done by the coordinator with the shell: no requirement row was lost (all 55 rewritten rows come back under the same ID). Every removed non-requirement paragraph that held a rule (the spec 02 conventions, Busy jobs, Read path, Report-only reads, the spec 10 CLI-only list, the spec 12 Layers, the spec 15 met list) is present in its rewritten form. Result: no must-fix left. Under R10, specs 00 to 16 stay `approved`.
