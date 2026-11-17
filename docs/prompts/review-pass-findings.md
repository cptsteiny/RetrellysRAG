# Review pass: findings and what was done

Working record of the review pass described at the end of
`kickoff-finish-specs.md`. The `spec-reviewer` agent cannot write files, so each
report is copied here when it arrives. A finding is `open` until the spec is
changed; then its line says what settled it.

How to use it in a new session: a spec listed under "Reviewed" needs no second
review unless it has changed much since. A spec not listed still needs its
reviewer. Fix every must-fix finding. Fix a should-fix finding where the fix is
small and certain; otherwise leave it `open` here and say why.

## Reviewed

| Spec | Reviewed | Must fix | Should fix | State |
|---|---|---|---|---|
| 00 | 2026-11-16 | 4 | 9 | 2 of 4 must-fix fixed, 2 recorded for the owner (questions 15 and 27); 7 of 9 should-fix fixed, 1 part fixed, 1 recorded for the owner (question 29) |
| 01 | 2026-11-16 | 8 | 13 | All 8 must-fix and all 13 should-fix findings fixed on 2026-11-16 |
| 02 | 2026-11-16 | 10 | 17 | All 10 must-fix fixed; 16 of 17 should-fix fixed, 1 part fixed (platform claims: open point 10, to test in the M0 plan); the note is open point 11 and owner question 31 |
| 03 | 2026-11-16 | 8 | 22 | 7 of 8 must-fix fixed, 1 recorded for the owner (question 23); 21 of 22 should-fix fixed, 1 part fixed (keys for parser heuristics) |
| 04 | 2026-11-16 | 10 | 19 | All 10 must-fix and all 19 should-fix fixed (by `spec-writer`); consent for eager hand-offs is owner question 32 |
| 05 | 2026-11-16 | 17 | 12 | All 17 must-fix fixed; 11 of 12 should-fix fixed, 1 part fixed (the bar for report artifacts: open point 11, M6 plan); owner question 34 |
| 06 | 2026-11-16 | 11 | 12 | All 11 must-fix fixed; 11 of 12 should-fix fixed, 1 part fixed (trial evidence at 5 % sampling: open point 13); owner question 35 |
| 07 | 2026-11-16 | 5 | 11 | All 5 must-fix and all 11 should-fix fixed (by `spec-writer`); two small confirmations are spec 07 open points 10 and 11 (owner question 33) |
| 08 | 2026-11-16 | 9 | 17 | 7 of 9 must-fix fixed, 2 recorded for the owner (questions 25 and 26); all 17 should-fix fixed |

## Spec 01 - data model and provenance

Reviewer: `spec-reviewer` on Sonnet, 2026-11-16. About 60 references checked.

### Must fix

| # | Finding | State |
|---|---|---|
| 1 | DAT-071 says a version row changes only in `status`, the status timestamps, `replaced_by`, `searchable` and `original_state`. ING-033 and section 11 step 5 (DAT-216) refresh `source_mtime_ns`; reprocessing (MST-126, DAT-060) changes `parser_version`, `processing_fingerprint`, `extracted_text_sha256` and `parse_status`. Spec 03 asked spec 01 for "mutable parse fields" and the `reprocessed` event; the event kind is listed, the fields are not. | Fixed: DAT-071 lists the fields that change, including the reprocessing fields |
| 2 | Section 9 (propagation) runs only on supersede, remove or expire. Reprocessing is not covered: ING-208 needs propagation "with the version as both old and new", a chunker change alters chunk ids and strands artifacts, and nothing says when `reprocessed` is written. | Fixed: DAT-166 runs propagation for a reprocessed version and writes `reprocessed` |
| 3 | Section 11 step 3 stats "the origin record's `fs_path`". ING-011 and ING-014 find the live file by joining the root's current path to the relative path, so after a moved folder or an import every item would read `missing`. Resolve through the root plus `fs_relative_path` (OPS-196 already restricts `fs_path` to `acquired_on_host`). | Fixed: section 11.1 step 3 resolves the live path through the root |
| 4 | DAT-078 picks "the newest retained version". DAT-074 says turning history on affects only versions superseded afterwards, so an older retained version is not `searchable`. QRY-054 copies the wording. Say "newest `searchable` version". | Fixed: DAT-078 and QRY-054 say "newest `searchable` version" |
| 5 | The chunk `block_type` enum (2.3) lacks `formula`, which spec 03 chunking steps 8 and 10 emit. Spec 03 also uses `list_item` where spec 01 has `list`. | Fixed: the enum has `formula`; `list_item` blocks map to `list` |
| 6 | DAT-165 and DAT-146 conflict with the `artifact_id` derivation of master section 5 (kind, input ids, generator fingerprint, no nonce): regenerating with the same inputs and generator (MOD-151) gives the tombstoned artifact's id again. State how the id stays unique, and amend the master derivation if needed. | Fixed: DAT-165 says the same kind, inputs and generator keep the id and rewrite the row; master unchanged |
| 7 | The chunk placement table refers to "Section 8.6" and "section 8.5", which do not exist (7.4 and 7.2). Section 11 has an 11.2 and no 11.1. | Fixed: references point to 7.4 and 7.2; heading 11.1 added |
| 8 | DAT-036 says `ingest.origin.redact_query` strips the query from every stored URL, but ING-011 keeps the query in a URL source's `canonical_uri` (so in `source_id`) and SEC-083 says the stored URL keeps the value so a sync can fetch it. Limit redaction to the origin URL fields, or say what happens to identity and fetching. | Fixed: DAT-036 limits the redaction to origin URL fields |

### Should fix

| # | Finding | State |
|---|---|---|
| 1 | Header: "Depends on" lists only spec 00 though the file relies on 02, 03, 04, 07, 08, 13, 15; "Implements" omits D-021 (date candidates, section 3); "D-032 (provenance parts)" matches nothing in D-032. | Fixed: header lists the interfaces and D-021; D-032 removed |
| 2 | DAT-190 and DAT-250 require a `source_version_id` and an address pin for every item, but section 10 defines none for a derived item, and TIR-180 returns transient `derived` items with no artifact. Say how both satisfy DAT-250 (through grounding) and what `verification` they get in step 7. | Fixed: DAT-190 and DAT-250 take a derived item's fields from its first grounding entry |
| 3 | The chunk entity lacks `index_header` (MST-064, ING-252, spec 02 `chunks`); the index-text sentence omits the code signature MST-064 includes. | Fixed: `index_header` added to the chunk; index-text sentence corrected |
| 4 | DAT-145 and `input_fingerprint` use `generator_fingerprint`, which the generator record does not list (spec 02 and MOD-242 do). | Fixed: `generator_fingerprint` added to the generator record |
| 5 | DAT-003 is untestable ("must try to fill"). Suggested: "A nullable field is null only when its source was read and held no value; each parser fixture that supplies the value asserts non-null." | Fixed: DAT-003 reworded as suggested |
| 6 | `open_source` says "up to a limit" but `query.open_source.max_chars` is not in section 14; `SEC_ORIGINAL_FLAGGED` is not in section 13. | Fixed: section 13 names `query.open_source.max_chars` and `SEC_ORIGINAL_FLAGGED` |
| 7 | Ledger events `original_stored` and `reprocessed` are listed but no requirement says when they are written. Is a DAT-053 backfill an event? ESC-101 needs chunk counts in the ledger `detail`. | Fixed: DAT-073 says when each event is written; `detail` carries `chunk_count` |
| 8 | DAT-079 and DAT-080 name no notice code (MST-201). | Fixed: `DAT_HISTORY_NOT_SEARCHABLE`, `DAT_NONCURRENT_VERSION` |
| 9 | A removed source whose file reappears is not described (status, ledger event). | Fixed: DAT-082 |
| 10 | Open point 2 is stale: `originals_purge` and the restore are OPS-190 to OPS-196; the date chooser is CFL-102, not CFL-105. | Fixed: open point 2 rewritten |
| 11 | Chunk region has no order field; spec 02 adds `region_no`. | Fixed: the region is keyed by `region_no` |
| 12 | Section 11: steps 1 to 5 return a result but step 6 still applies to them; step 7 gives no reason value for derived items. | Fixed: steps 6 and 7 of section 11.1 |
| 13 | DAT-147 says "short grace period"; name `data.vectors.reuse_grace_hours` (STO-103). | Fixed: DAT-147 names `data.vectors.reuse_grace_hours` |

### Notes

- STO-055 now cites DAT-216. Fixed.
- TIR-123 now says a prefix is tombstoned when its own chunk is lost and stale when a context chunk is lost. Fixed.
- Spec 07's inventory now cites DAT-074. Fixed.
- MST-200 now reads as DAT-078 does: the newest searchable version dated on or before `as_of`. Fixed.
- Section 10 now says `content_hash` is the version's `content_sha256`. Fixed.

## Spec 03 - ingestion

Reviewer: `spec-reviewer` on Sonnet, 2026-11-16. About 55 references checked.
Clean: licences (ING-122 against research 04's trap list), key roots, tool names
and owners, the milestone split, and the `[LIT]` figures spot-checked in research
03 and 04.

### Must fix

| # | Finding | State |
|---|---|---|
| 1 | ING-142 packs table rows to `ingest.chunk.target_tokens`; section 11 step 9 says a table that "fits the hard maximum is one chunk, even above the target". Exempt tables from step 9, or say step 8 wins. | Fixed: step 9 exempts tables; rows pack to the target (ING-142) |
| 2 | ING-092 and ING-094 apply to `skip` mode, but section 7, ING-093, spec 01 section 2.1 and SEC-074 say `skip` leaves no version. Limit both to `report` and `mask`; in `skip`, findings go in the run report only. | Fixed: ING-092 covers `report` and `mask` only; ING-094 says `skip` findings go to the run report |
| 3 | ING-144 and step 8 make the table summary a derived artifact (MST-066). D-037 says "one summary chunk plus row-group chunks". The file does not say it differs from D-037 and "Open points" does not list it. | Recorded: spec 03 open point 3 and owner question 23 (the summary stays a derived artifact, MST-066, D-020) |
| 4 | ING-002 and ING-003: `processed` means steps 3 to 7 committed and `indexed` means step 8 done, but ING-003 commits steps 3 to 7 and the step 8 keyword rows in one transaction, so after a crash the two states cannot be told apart. | Fixed: the `processed` state is gone; `indexed` is the one transaction of ING-003 (spec 02 too) |
| 5 | ING-090 cannot be met in the stated order: it scans titles, date `raw_text`, table cells and captions and says no unmasked text is persisted, but those values come from steps 5 and 6, after scan step 3. Say the mask is applied to each value when it is produced, before any write, and name what is scanned. | Fixed: ING-090 and ING-001 say what is scanned and when |
| 6 | ING-352 claims a full error list but omits `ING_TOKENIZER_MISSING` (section 11 step 1; OPS-136) and `ING_ROOT_NAME_FIXED` (ING-014). The `ingest` error list in section 18 omits both, and spec 10 copies the omission. | Fixed: both codes added to ING-352, section 18 and spec 10 |
| 7 | ING-181 source (4) `ingest.scope.defaults` duplicates `conflicts.scope_defaults` (CFL-015 source 4; spec 12). Two keys hold one concept. | Fixed: `ingest.scope.defaults` removed; `conflicts.scope_defaults` is the one key (specs 03 and 12) |
| 8 | Chunk `block_type` is undefined for formula chunks (step 8; not in spec 01's enum) and for a text chunk that mixes paragraphs and lists (step 10). | Fixed: step 10 states the rule; spec 01's enum has `formula` |

### Should fix

| # | Finding | State |
|---|---|---|
| 1 | ING-001 reverses scan and parse for execution but D-037 lists scan before parse; not in "Open points". | Recorded: open point 3 and owner question 23 |
| 2 | Section 9.1: `tables` is on everywhere; D-037 says "on when a layout parser is installed". Record the wider reading in "Open points". | Recorded: open point 3 and owner question 23 |
| 3 | ING-045: "identifiers do not change" is wrong for chunk ids (the chunker version is part of `chunk_id`, ING-207, ING-208). Say "source and version identifiers". | Fixed: ING-045 |
| 4 | Section 11 steps 2 and 5 do not say whether sections nest; define chunking sections as the text between consecutive headings. | Fixed: step 2 defines a chunking section as the run between consecutive headings |
| 5 | ING-006 gives no notice code though MOD-075 cites "the notice of ING-006" (MOD-154 raises `MOD_EMBED_TRUNCATION`); ING-006 names no call to spec 09 (`pick_embedder`, MOD-070). | Fixed: ING-006 names `MOD_EMBED_TRUNCATION` and `pick_embedder` |
| 6 | ING-153 against the layout extra row ("OCR of scanned pages"): say which applies when layout is on and OCR is not installed; define a PDF with some scanned pages and when `parse_status = partial` is set. | Fixed: OCR comes from the `[ocr]` extra alone; a PDF with some scanned pages is `partial` (ING-153) |
| 7 | ING-121 allows MIT, BSD, Apache-2.0, CC0; SEC-301 also allows ISC and PSF. Open point 1 plans `httpx`, which pulls in `certifi` (MPL-2.0, from the reviewer's own knowledge), against ING-122's MPL stance. | Part fixed: ING-121 now matches SEC-301. `certifi` is MPL-2.0 and `httpx` requires it (checked): owner question 24 |
| 8 | ING-041: "at least 20" does not say what is counted and has no key. | Fixed: ING-041 says 20 sources; it still has no key |
| 9 | ING-013 and section 4 step 5: a deleted single `file` root is "missing", so `unavailable` and never `removed`. Define it. | Fixed: a `file` root whose file is gone is `unavailable`; the user removes it with `document_remove` (ING-013) |
| 10 | ING-012: ownership is "the root declared first"; nothing says what happens when that root is removed or reordered. | Fixed: ownership is evaluated at every sync; a change of owner is a move (ING-012) |
| 11 | ING-032: a dry run for a URL without validators needs a full fetch, but the text allows only conditional requests. | Fixed: a URL with no stored validator is not fetched in a dry run and is reported `unchecked` (ING-032) |
| 12 | ING-290: no time estimate exists for a first run (ING-032 needs a previous run report). | Fixed: a first run estimates from the bytes to read and the timing results (ING-290, MOD-064) |
| 13 | ING-274: "once a day" has no trigger when no daemon runs (MST-020). | Fixed: the full pass runs when the last one is over a day old, at the end of a run, at server start and daily in the lease holder (ING-274) |
| 14 | Section 8.3: no extension-to-`format_id` table and no `code:<language>` list; spec 05 relies on "source-code extensions of spec 03". | Fixed: ING-117 lists the extensions per `format_id` and per bundled grammar |
| 15 | ING-141: no escaping for `|` or newline inside cells; ING-144 gives no summary template, so output is not deterministic. | Fixed: cell escaping (ING-141) and a fixed summary text (ING-144) |
| 16 | ING-095: "affected chunks" is undefined; the step where the injection check runs is not named. | Fixed: ING-095 defines an affected chunk and names step 10 for the injection check |
| 17 | Step 6 says "`pysbd` when installed" but `ingest.chunk.sentence_splitter` defaults to `builtin`. | Fixed: step 6 names the key |
| 18 | `[CAL]` values with no key: ING-071 timeouts, the ING-041 minimum, ING-114 numbers, ING-172, ING-245, ING-251, ING-350. Numbers with no marker: ING-114 "minimum 5 pages" and "120 characters", ING-161 (1980, 0.1), ING-170 "120", ING-172 "200 / 5,000", ING-183 "64 / 50", ING-350 "100", "at most 10 %" in the key table. | Part fixed: the unmarked numbers carry `[CAL]`; the mass-removal minimum has a key (`ingest.sync.min_removed_for_guard`). Left: keys for the parser heuristics (ING-071, ING-114, ING-172, ING-245, ING-251, ING-350), to add when they are calibrated in the M1 plan |
| 19 | `ingest.chunk.target_tokens` 350 is marked `[LIT]`, but research 04 section 4.1 calls its values starting points. Mark it `[CAL]`. | Fixed: 350 and 0 are `[CAL]` in specs 03 and 12 |
| 20 | Header and section 22 omit specs 09, 07 and 13 as dependencies. | Fixed: header lists 07, 09, 13 |
| 21 | ING-001, ING-200 and ING-333 are untestable as written. Suggested for ING-001: "In every document's events, `parse` starts before `scan`." For ING-200: "Fixture documents produce the expected chunk boundaries." | Fixed: ING-001, ING-200 and ING-333 reworded |
| 22 | ING-093: a `skipped_secret` file is a changed file on every sync, so it is parsed again each time. Record it as ING-046 does. | Fixed: ING-093 records the skip |

### Notes

- Spec 13 now cites ING section 18 for the `document_remove` selectors. Fixed.
- `sync` can remove sources without approval while `document_remove` needs it; ING-041 is the only guard (owner question 15).
- ING-011 folds case on Windows; a corpus imported to Linux then joins a case-folded path to a case-sensitive file system. Open.
- SEC-092 sets `ingest.limits.max_archive_*`; spec 15 owns those keys and spec 12 lists them. No change needed.
- The file is 530 lines against the 250 to 450 guide.

## Spec 08 - conflict resolution

Reviewer: `spec-reviewer` on Sonnet, 2026-11-16. About 55 references checked.
Clean: D-013, D-014 and D-021 otherwise agree (cascade order, pair cap of 20, date
precedence, detection levels); the licensing section matches research 08; all 35
keys are in spec 12 section 5.6; the milestones agree with D-041 and with specs
09, 10 and 13; no placeholder words.

### Must fix

| # | Finding | State |
|---|---|---|
| 1 | Section 12 intro says "Spec 01 reserves a `claim` derived-artifact kind for spec 08". Spec 01's kind list has no `claim`, nor has the master glossary. Delete the sentence, or add the kind to spec 01. | Fixed: the sentence is gone; a claim is built per query and is not a derived artifact |
| 2 | CFL-138 and lifecycle step 5: a ruling survives a source change when the member passage hash is unchanged. D-021 says rulings "expire when a source changes". A departure not listed in "Open points". | Recorded: spec 08 open point 7 and owner question 25 (the spec keeps the passage-level reading) |
| 3 | CFL-140: "Where user configuration has switched approval off ... the call acts at once". D-021 says rulings are "saved only with explicit user approval" and D-038 requires approval on every call; MST-134 does not exempt rulings. Exempt `ruling_save` and `ruling_revoke` from the MST-134 switch, or list the departure. | Fixed: pre-approval never covers `ruling_save` or `ruling_revoke` (MST-134, CFL-140, SEC-198, CFG-105, CFG-204, OPS-087) |
| 4 | CFL-117, section 10.1 `strict` and CFL-003: `strict` withholds losing claims from the ranked list, including those that lost on trust. D-015 says trust "never removes the lower-trust claim"; D-013 says "every losing claim stays in the results" and rejected "resolve and hide losers". The claim stays in `withheld` but not in the results. Put `strict` under "Open points", or exclude `lower_trust` losses from withholding. | Recorded: spec 08 open point 8 and owner question 26 |
| 5 | CFL-110 and CFL-114 against section 6.2 policy 3 and CFL-122, CFL-123. With the default empty `authority_classes` every source is unclassified and under the default `abstain` the authority policy "must not fire", so trust-tier-only resolution is unreachable by default; rule 3 of 5.1 types `authority_gap` only when classes are comparable and differ. State whether a trust tier alone triggers `authority_gap` and the policy. D-015 requires trust to act in resolution. | Fixed: a difference in trust tier alone gives type `authority_gap` and fires the authority policy (5.1 rule 3, policy 3, CFL-110, CFL-114, CFL-122) |
| 6 | CFL-165 ("`as_of` affects recency and nothing else") contradicts CFL-105, which also excludes claims from corroboration, bars them from being preferred and sets the role `postdates_as_of`; DAT-078 adds version selection. Reword CFL-165. | Fixed: CFL-165 reworded |
| 7 | CFL-003 says the pipeline "never removes an evidence item", but CFL-011, CFL-012 and QRY-123 make duplicate copies non-items listed only in `copies`. Name the duplicate-collapse exception. | Fixed: CFL-003 names the duplicate-collapse exception |
| 8 | CFL-015 (4) `conflicts.scope_defaults` duplicated `ingest.scope.defaults` (ING-181) with different confidences (0.5 against 0.9). CFL-016's origins (`metadata`, `path`, `heading`, `text`, `default`, `query`) omit ING-181's `vcs`. CFL-019 says spec 03 and the pipeline give "the same answer", but ING-181 does no heading or text extraction. | Fixed: CFL-016 lists `vcs` and keeps `query` for the query context; CFL-019 says the work is divided, not repeated |
| 9 | D-038 says every switch and threshold is exposed. CFL-021 calls the antonym list "configurable" but gives no key; the NLI entailment 0.80 of section 4.2, the scope-confidence floor 0.6 (CFL-018), the R1 and R2 constants and the judge cap 0.9 (CFL-061) have no keys in section 14 (so none in spec 12 section 5.6). | Fixed: ten keys added to section 14 and to spec 12 section 5.6 |

### Should fix

| # | Finding | State |
|---|---|---|
| 1 | Section 12.3 lists `members_detail`, but spec 14's `query_conflict` record omits it. | Fixed: spec 14's `query_conflict` lists `members_detail` |
| 2 | CFL-034 says a 0.2B model "would take tens of seconds for 40 sentence pairs"; research 08 section 4 says 8 to 14 s. | Fixed: CFL-034 says 8 to 14 s |
| 3 | Section 11 says the compact fields are "exactly" five, then lists `withheld` as compact; master 8.1 has five. State it as an extension. | Fixed: section 11 states `withheld` as this spec's addition under `strict` |
| 4 | Stage 4 step 1 says for `show_all` "skip to step 4"; it should be step 5. | Fixed |
| 5 | Outcome `split` (policy 2, CFL-131) is not among the three outcomes of CFL-071; nothing says whether `split` ends the cascade, and policy 7 gives roles `contender` or `contested`, not `scoped`. | Fixed: `split` is an outcome (CFL-071) that ends the cascade (CFL-072); policy 7 says when a role is `contender` and when `contested` |
| 6 | Stage 2 step 5 builds conflicts from "contradicting pairs", leaving out `supersession` pairs from R3; how a multi-member conflict gets its type and scope is undefined. | Fixed: step 5 includes `supersession` pairs; CFL-063 types a conflict of more than two members |
| 7 | Section 5.1, the policy table of 6.2, 6.3, the scoring steps of 4.2 and the `resolution` table hold testable behaviour with no `CFL-` IDs. | Fixed: CFL-036, CFL-064, CFL-075 and CFL-163 make the steps and tables requirements |
| 8 | Policy confidence is never defined, so CFL-074 cannot be tested. | Fixed: CFL-074 defines each policy's confidence |
| 9 | CFL-081 weights use `authority_rank`, but CFL-116 says the trust tier feeds the tie-breaker. | Fixed: CFL-081 defines `authority_rank` by CFL-122 |
| 10 | Unmarked numbers: R1 "3 identical tokens", the CFL-015 confidences 0.9, 0.8, 0.6, 0.5, 5-shingle, "top five rare terms", "fewer than 3 independent sources" in policy 5, and the `[CAL]` "300 characters" of CFL-132, which has no key. | Fixed: the numbers carry `[CAL]`; the R1 context, the total-sources bar and the ruling quote length have keys. The shingle size and the rare-term count are `[CAL]` constants with no key |
| 11 | CFL-016 lists origin `query`, but CFL-017 says query qualifiers are never attached to claims. | Fixed with must-fix 8 |
| 12 | CFL-143 says the "first query after" a lapse gets `CFL_RULING_LAPSED`; step 6 and CFL-184 show it only when the conflict recurs, once per session. | Fixed: CFL-143 |
| 13 | CFL-043 covers consent for `llm` detection only. Adjudication consent has no rule though COR-063 cites CFL-043 for it; the `delegated` cost class is not covered. | Fixed: CFL-043 covers adjudication and the `delegated` cost class |
| 14 | Spec 05 assumes depth `fast` forces level `free` and cites CFL-166, which does not say that. `analyze` (1.1) does not list the duplicate groups spec 05 step 4 consumes. QRY-054 calls `choose_document_date`, which spec 08 never defines. | Fixed: CFL-166 states the `fast` rule, `analyze` returns the duplicate groups, CFL-102 names `choose_document_date` |
| 15 | `ms_per_pair` (CFL-032, CFL-033) means per sentence pair, but "pair" elsewhere means chunk pair. | Fixed: CFL-032 says a pair in `ms_per_pair` is a sentence pair |
| 16 | CFL-172 ends with "and so on": list the reason codes. | Fixed: CFL-076 is the closed list of abstain reason codes and CFL-172 uses it |
| 17 | The header omits D-010, D-017, D-018, D-039 and D-040, which the body uses. CFL-041 omits the standing instruction that SEC-017 says every document-bearing prompt carries. | Fixed: header and CFL-041 |

### Notes

- Findings 2, 3 and 4 are departures from decisions. If the spec keeps its reading, each goes to "Open points" and to the owner questions in the kickoff.

## Spec 00 - master spec

Reviewer: `spec-reviewer` on Sonnet, 2026-11-16. About 45 references checked.
Clean: all 44 tool names, toolsets and approval markings agree between master
section 11 and spec 10 (the master has no read-only or destructive column; spec 10
owns those hints); all 14 roots and the five layer names match spec 12; identifier
forms match specs 08, 09, 13 and 14 apart from should-fix 6; the vocabularies
(switches, roles, depth, trust tier, verification, cloud permission, escalation
mode) are used exactly in specs 04, 05, 06, 08, 09, 10, 12 and 15; the prefix
table of the specs README and the file list of master section 13 agree.

### Must fix

| # | Finding | State |
|---|---|---|
| 1 | MST-203 says every evidence package has a `content_notice`. API-062 says "A result with no `UText` omits it". An abstention is an evidence package with no `UText`, so the two disagree. The example JSON in 8.1 also omits `content_notice`. | Fixed: API-062 says an evidence package always carries the notice, an abstention included; the example in 8.1 has the field |
| 2 | Section 8.4 lists `intra_document` as an eighth conflict type. D-021 lists seven, and spec 08 says "D-021's seven plus research 02 type C7". No decision records the addition. | Recorded: master open point 1, spec 08 open point 9 and owner question 27 |
| 3 | Section 11 catalog against D-038 and D-026. D-038: "Tools that delete, spend money or save a ruling require approval on every call". These can spend or delete but carry no "yes": `model_bakeoff`, `eval_run`, `golden_add` (paid runs: consent), `corpus_configure` (spend keys), `sync` (removals), `snapshot` `delete`. Owner question 15 covers only the delete side. | Recorded: owner question 15 now covers the spend side too |
| 4 | MST-134 lists three cases a pre-approval never covers. OPS-034 adds a fourth, the export confirmed under SEC-291 (secrets found in text). SEC-198 lists only the cloud permission and the flagged-original export. | Fixed: MST-134 and SEC-198 list the SEC-291 export, and the two ruling tools |

### Should fix

| # | Finding | State |
|---|---|---|
| 1 | MST-133 says a gated action becomes a pending approval only "on a host without elicitation". API-096, OPS-073 step 7 and API-100 also create one when elicitation is cancelled, times out or errors; SEC-197 does so for the CLI without a terminal. | Fixed: MST-133 |
| 2 | MST-020 says "one elected worker". MST-032 and the `worker_leases` table are per corpus; D-029 says one process is elected. State which applies. | Part fixed: MST-020 now says one elected worker at a time per corpus (MST-032). Whether D-029 means one worker for the whole data home is spec 02 open point 11 and owner question 31 |
| 3 | The header's "Implements decisions" omits decisions the body implements: D-010 (6.3), D-013 to D-017, D-020 to D-022, D-024, D-028, D-032, D-033, D-036, D-037, D-039, D-040. D-041 is listed, but the body has no milestone definitions. Section 13 and 8.4 refer to subsystem prefixes, but the master has no prefix table (it is only in the specs README); MST-101 and MST-201 say "subsystem prefix" without defining the set. | Fixed: the header; section 13 has a prefix column and a sentence on milestones; MST-101 and MST-201 refer to it |
| 4 | MST-001 ("within seconds"), MST-010 ("everything they would expect") and MST-024 ("Everything is measurable") are not testable as written. | Fixed: MST-001, MST-010, MST-024 |
| 5 | The T0 row's "about 200k tokens `[LIT]`" cites no source (research 01 carries it). | Fixed: research 01, section 2 |
| 6 | Identifiers: `conflict_id` is "SHA-256 of the sorted member chunk hashes", where spec 08 hashes the sorted `text_sha256` values. Other specs use ids the table lacks (`event_id`, `entry_id`, `budget_id`, `lease_token`, `consent_ref`): add them, or say table-local keys belong to the spec that uses them. | Fixed: `conflict_id` wording; a sentence says single-spec identifiers belong to the owning spec |
| 7 | Row order: MST-094 precedes MST-093; MST-126 and MST-127 precede MST-122; MST-203 precedes MST-200 to MST-202; MST-132 follows MST-134. Reorder rows only; never renumber. | Fixed for MST-093, MST-122 and MST-132. MST-203 stays in 8.3 because it is a rule of the package |
| 8 | Section 10 says "and the like" in a closed list of process settings. Spec 12 section 4 adds default provider, plugin cache directory and CLI output format. | Fixed: the eight settings are named and spec 12 section 4 is cited |
| 9 | D-036 says the response reports "which tier contributed each item". The contributing tier is in the expanded form only (8.2). Show it in the compact form or note the departure. | Recorded: master open point 3 and owner question 29 |

### Notes

- T4 against D-010: recorded as master open point 2 and owner question 28.
- `model/` and `models/` in section 3.3 are easy to confuse. Open.

## Spec 04 - retrieval tiers

Reviewer: `spec-reviewer` on Sonnet, 2026-11-16. About 55 references checked.
Clean: switch names, tiers, cost classes and roles match master 6.1, 6.2, 6.3 and
7; D-011, D-012, D-022, D-042 and the lazy defaults agree; no placeholder words;
licences are fine (spaCy `en_core_web_lg` MIT, `graspologic-native` MIT, NetworkX
BSD-3, GPL Leiden tools excluded); configuration defaults and types match spec 12
section 5.

### Must fix

| # | Finding | State |
|---|---|---|
| 1 | Section 2.1 `Candidate`: `unit` has no value for the transient `derived` points of TIR-180 and TIR-240, and the structure has no `text`, `derived_kind` or `grounding` (MST-080, QRY-064 g). The points cannot be returned as written. Add a `point` unit with those fields. | Fixed: `Candidate` gains unit `point` and the fields `derived_kind`, `text`, `grounding`, `verification` (2.1); TIR-180 and TIR-240 return `point` candidates (`community_point`, `global_point`) |
| 2 | TIR-201: several `entity` or `relation` artifacts from one chunk and one generator get the same `artifact_id` (master section 5: kind, inputs, generator), which DAT-146 and DAT-165 forbid. Add the entity or relation key to the derivation, or store one artifact per chunk. | Fixed: TIR-201 adds an `item_key`, and master section 5 now includes it in the `artifact_id` derivation |
| 3 | TIR-001, TIR-021, TIR-233: "only artifacts with status `valid`" and "stale artifacts are not returned" contradict DAT-164, which returns stale ones when `query.stale_derived = flag`. | Fixed: TIR-001, TIR-021 and TIR-233 return stale artifacts only when `query.stale_derived = flag`, flagged `stale`, and never use a stale report as map input (DAT-164) |
| 4 | TIR-003 "never returns more than `k`" contradicts TIR-040 "returns every document" for a corpus that fits the budget. Add an exception. | Fixed: TIR-003 excepts `scan` when the whole corpus fits the budget (TIR-040) |
| 5 | Section 14: `tiers.t5.merge.*` and `tiers.t4.diagnostics.*` have no sub-key names, here or in spec 12. Values with no key: the 0.5 rerank gate (TIR-186), follow-up weight 0.5 (TIR-245), 8,000-token map batches (8.5 step 6, 9.5 step 2), the 0.05 alpha step (TIR-072), the 5-word predicate limit (9.1), the 4-token n-gram (8.3). "Entity rules version" in `graph_fp` (2.4, TIR-153) is undefined. Spec 07 says "a key that changes what an index holds marks that asset stale (spec 04)", but this file never says which keys. | Fixed: every value now has a key in section 14 (`tiers.t1.alpha_step`, `tiers.t4.rerank_gate_prob`, `tiers.t5.follow_up_weight`, `tiers.t4.map_batch_tokens`, `tiers.t5.map_batch_tokens`, `tiers.t5.predicate_max_words`, `tiers.t4.seed_ngram_max`); sub-keys named for `tiers.t5.merge.*` (8) and `tiers.t4.diagnostics.*` (7); TIR-154 defines `graph_fp`, the entity rules version and lists which keys mark which asset stale |
| 6 | Consent: TIR-120 to TIR-123, TIR-203 and TIR-232 never name `request_consent`, `origin` (`lazy_promotion`, `regeneration`, `ingestion_handoff`) or `mode` (`lazy`, `eager`). OPS-037 covers a request only with those values, and OPS-030 needs a `consent_ref`. TIR-006's cloud check duplicates step 2 of spec 13's consent procedure. | Fixed: TIR-007 (new) routes every `paid`, `delegated` or `cpu-heavy` job through `request_consent` with `origin` and `mode` per trigger; TIR-006 now calls `check_cloud` for query-time steps only and leaves the job check to step 2 of the consent procedure; TIR-120 to TIR-123, TIR-152, TIR-203, TIR-232, TIR-260 use it |
| 7 | TIR-005: `Budget` "zero LLM values forbid LLM calls", but OPS-053 says a cap of 0 means no cap, and OPS-061 takes the smaller of the caller's budget and the ceilings. Define the conversion. `max_ms` has no behaviour except in TIR-092 and TIR-174. | Fixed: TIR-009 (new) defines the `Budget` conversion (a ceiling of 0 is skipped, a `Budget` value of 0 forbids spend); TIR-094 (new) gives `max_ms` its behaviour; TIR-005 says jobs are not governed by `Budget` |
| 8 | Interfaces others expect are missing. Spec 06 (table in its section 4) has T3 `cpu-heavy` for a local `prefix` model, but TIR-114 gives only `paid` or `delegated`. The spec 06 probe runs "spec 04's community routine on the sample graph" with different seeds, and no such callable exists. `deeper` entries (TIR-005, `RetrieverResult`) need the QRY-095 fields and reason codes. | Fixed: 2.2 and TIR-114 add `cpu-heavy` for a local `prefix` (and `extract`, `summarize`) model; TIR-175 (new) is the callable `partition_communities` for the spec 06 probe; `deeper` entries carry the QRY-095 fields and reasons (2.1, TIR-008) |
| 9 | Milestones: TIR-231 (community key) is M6 in the spec 16 map, but TIR-173 and the `community` node use it in M5. TIR-062 (embedder backfill) is M3 in section 15 and M1 in the map. TIR-101 (LLM phrasings) is M4 in section 15 and M2 in the map. Section 5.3 step 1 uses TIR-272, which is M3 in the map. | Fixed: decided by dependency in section 15 (see "Needed in other files", spec 16): TIR-062 M1 (parameter) with M3 use; TIR-101 M4; TIR-231 M5; TIR-272 M3, and the embed job's use of it (5.3 step 1) moved to M3. `RetrievalStats` fields split M1 and M2 (TIR-105, section 15) |
| 10 | `[LIT]` claims the research does not support. TIR-090: "MiniLM-class ... about 1.1 s for 20 pairs"; research 03 section 5.2 gives about 1.1 s for jina-reranker-v1-tiny-en, extrapolated, and about 0.75 s for MiniLM-L6. TIR-056: static query embedding "well under a second `[LIT]`" is marked as an estimate in research 03 section 3.4. | Fixed: TIR-090 now states 2.7 s for 50 pairs, about 1.1 s for 20 (jina tiny, extrapolated) and about 0.75 s (MiniLM-L6); TIR-056 states query embedding as an estimate with a `[CAL]` bound |

### Should fix

| # | Finding | State |
|---|---|---|
| 1 | TIR-160: damping 0.85 and tolerance 1e-6 are the benchmark's settings (research 04 section 8.4), not evidence. TIR-070 `rrf_k` rests on a blog source. Batch sizes 32 and 16 (5.3 step 4) are benchmark setup. TIR-163's 300 MB and 100 MB are measured or unverified figures. Relabel `[CAL]` or say "measured setting". | Fixed: TIR-160 damping and tolerance, TIR-070 `rrf_k` and the 5.3 batch sizes relabelled `[CAL]` with the benchmark named; TIR-163 figures split into `[CAL]` bound and measured `[LIT]`, the 100 MB steady figure called an estimate. Section 14 matches |
| 2 | TIR-171 cites 15 s at resolution 0.01, but TIR-172 uses graph density, which is far lower. | Fixed: TIR-171 says the 15 s was measured at resolution 0.01 on a planted graph; time at the density-based resolution is unmeasured (also in open point 9) |
| 3 | TIR-056, TIR-163, TIR-151, TIR-112 and TIR-052 state measurements, not requirements: write "median at most X `[CAL]` on the reference CPU (measured Y `[LIT]`)". TIR-192, TIR-280, TIR-282 and TIR-241 are untestable: give each a checkable form. | Fixed: TIR-056, 163, 151, 112, 052 are now "at most X `[CAL]` (measured Y `[LIT]`)" or a checkable estimate test; TIR-192, 241, 280, 282 each have a test form |
| 4 | TIR-105: no field names, "overlap" has no denominator, and `dense_spread` (spec 05 section 7.1) is missing. Say it is always computed whatever `query.weak_result_signals` is (QRY-071). | Fixed: TIR-105 names every field, defines the overlap denominator, adds `dense_spread`, and says it is always computed (QRY-071) |
| 5 | Notice codes are missing for TIR-006, 014, 015, 016 and 092. Abstain and reason-code vocabularies (`error`, `no_match`, `no_seed`, `none_relevant`, `no_communities`) have no list. | Fixed: TIR-008 (new) lists abstain reasons, availability reasons and every notice code; new codes for TIR-006, 014, 015, 016, 092 (and 094) |
| 6 | TIR-014 returns reports "as `derived` candidates", but TIR-240 says `artifact`. | Fixed: TIR-014 returns reports as `artifact` candidates |
| 7 | Index text is undefined for `entity`, `relation` and `community_report` artifacts (TIR-220, 9.5, STO-096). Who writes their keyword rows and vectors on acceptance is not stated. | Fixed: TIR-204 (entity, relation) and TIR-235 (report) define index text and say who writes keyword rows (`index_changes`, TIR-025) and vectors (`embed` job) |
| 8 | No job builds keyword rows when `index.lexical` turns on (T0 to T1, ESC-021). Reference `rebuild_keyword_index` (STO-283) in TIR-028. TIR-028 also lacks a table of unit, cost class and priority per job. | Fixed: TIR-028 now has a table of unit and cost class per job, priority rule, and the `rebuild_keyword_index` (STO-283) and `embed` enqueues when `index.lexical` or `index.dense` turns on |
| 9 | TIR-052 and TIR-055 say "chunks", but artifact rows share the index (STO-096). Say whether artifacts count toward `lexical_k` and `dense_k`. | Fixed: TIR-053 (new): base lists include chunks plus `table_summary` and `figure_description`; `lexical_k` and `dense_k` count both; entity, relation and report rows are excluded |
| 10 | TIR-152: "worker runs `graph_update` at idle" has no trigger, because TIR-026 says lazy switches name nothing. TIR-174 "after a full build" is undefined for a partial lazy graph. | Fixed: TIR-152 gives `lazy_promotion` as the trigger for `graph_update`; TIR-174 defines "full build" and the partial-graph case |
| 11 | TIR-027: line 1 repeats the path and symbol that the index header already holds for code (ING-244, ING-241). | Fixed: TIR-027 line 1 is the heading path only; code path and symbol come from the index header (ING-244) |
| 12 | Section 8.1: sentence nodes all share `ref = chunk_seq`, so the "upserts" of TIR-150 have no key. Spec 03 step 6 says sentence splitting "is used nowhere else". The splitter is unnamed. | Fixed: sentence `ref` is `chunk_seq:ordinal` (TIR-150; spec 02 `graph_nodes.ref`), and spec 03 step 6 names spec 04 as a second user of the splitter |
| 13 | TIR-063: say whether the re-embed list also applies to a `building` space. | Fixed: TIR-063 applies to `active` and `building` spaces |
| 14 | TIR-100 reranks inside `multi_phrasing`, which overlaps QRY-056's joint rerank (D-032). | Fixed: TIR-100 no longer reranks; spec 05's joint rerank (QRY-056) does |
| 15 | TIR-110 says "as MOD-024 requires for all providers", but MOD-024 covers `work_submit` only. The 50% figure is stated twice. | Fixed: TIR-110 says the MOD-024 checks apply to every provider by this requirement, and refers to the MOD-024 limit without repeating 50% |
| 16 | TIR-030 lacks `outcome` (MST-110). The MST-065 rule (a figure chunk with no caption is never returned) is not stated for retrievers. | Fixed: TIR-030 adds `outcome`; TIR-001 states the MST-065 figure rule |
| 17 | The row of 2.4 ("old one tombstoned") disagrees with TIR-234's 7-day grace. | Fixed: the 2.4 report row now matches TIR-233 and TIR-234 |
| 18 | The header omits D-006, D-010, D-020, D-032, D-036 and D-039. | Fixed: header lists D-006, D-010, D-020, D-032, D-036, D-039 as "observes" |
| 19 | Jaro-Winkler has no named library or licence. | Fixed: Jaro-Winkler is implemented in the project, standard definition, no dependency, so no licence question (8.1, 9.2) |

### Notes

- `query.weak_result_signals`: a sentence after the 2.2 table says spec 05 owns it.
- 0.5 against 0.05: TIR-186 says its bar is the gate's, with key `tiers.t4.rerank_gate_prob`.
- TIR-240 names the 8B-model result of Han et al.
- Spec 10 has no per-spec notice list, so the `TIR_` codes of TIR-008 need no entry there.

## Spec 02 - storage

Reviewer: `spec-reviewer` on Sonnet, 2026-11-16. About 75 references checked.
Clean: the lease per corpus agrees with MST-032 and MST-034; `secure_delete`
(SEC-225) and `data.home` (CFG-203, CFG-053, CFG-113) agree with specs 12 and 15;
the `[LIT]` spot-checks against research 04 pass (STO-091, STO-094, STO-121,
STO-122, STO-130, STO-233, STO-231); epoch use agrees with QRY-180, QRY-183,
CFG-038, COR-062 and OPS-139 apart from must-fix 4 and 5; every `STO` ID cited by
other specs exists; licences: filelock (MIT), portalocker (BSD-3), usearch
(Apache-2.0).

### Must fix

| # | Finding | State |
|---|---|---|
| 1 | STO-001: "Every file other than the three databases ... is rebuildable ... The originals store is the one exception" is false. Figure crops (STO-145: "survives an originals purge") are not rebuildable; neither are `config.toml`, `catalog/user.toml`, snapshots or `evals/<run_id>.json`. MST-019 covers only vector files and approximate indexes. Limit the claim to derived files in a corpus directory and list the exceptions. | Fixed: STO-001 now limits "rebuildable" to derived files (vector files, approximate indexes, `tmp/`, the plugin cache) and lists the non-derived files (originals, figure crops, `config.toml`, `models/catalog/user.toml`, weights, snapshots, backups, migration copies, `evals/` reports) |
| 2 | Lease, Acquire step 3 and Release: Release deletes the registry row, and Acquire writes "`generation` + 1 (1 if no row)". The generation restarts, so fencing (STO-162, STO-195) fails: stalled A holds generation 1, B takes 2 and exits cleanly, C takes 1, and A's checkpoint `WHERE lease_generation=1` succeeds. Keep the row on release and clear its holder, or keep the counter elsewhere. | Fixed: Release keeps the `worker_leases` row and clears `holder_id`; Acquire steps 3 and 4 handle a null holder; with no row the generation is 1 plus the highest `jobs.lease_generation`; the row is deleted only with its corpus (STO-017). New STO-196 states the rule with the A, B, C test; STO-195 now tests that the old holder writes zero rows |
| 3 | STO-166 counts jobs "returned `data.worker.max_crash_resumes` times", but `jobs` has no such counter. `attempts` rises on every claim (STO-161), including preemption (STO-165) and resume. Add a `crash_resumes` column. | Fixed: `jobs.crash_resumes` column added; STO-166 increments it only at crash recovery and fails the job when it reaches `data.worker.max_crash_resumes`; `attempts` is described as claims only |
| 4 | STO-151 lists what raises the epoch but omits artifact validity changes: accepting a work item (STO-169) or making an artifact `valid` replaces a `chunk_fts` row (STO-093, STO-096), so MST-123 requires a raise. It also omits graph writes (STO-154 raises it separately) and approximate-index state changes, and never gives the reason `settings:<key>` that CFG-038, CFG-254 and COR-061 require. | Fixed: STO-151 is now a table of every change MST-123 calls visible (document, propagation, artifact validity including work-item acceptance, embedding batch, generation swap or activation, keyword and approximate-index changes, graph writes, settings, relocation, restore) with its `last_reason`, including `settings:<key>` (first flagged key, COR-061, CFG-038, CFG-254) |
| 5 | STO-190 says "Only the lease holder writes corpus content". STO-053, STO-169 and MOD-020 let any process accept work items, which writes `derived_artifacts`, links, `chunk_fts` and the epoch. Make STO-190 refer to the STO-053 exceptions. | Fixed: STO-190 refers to the STO-053 exceptions; STO-053 lists the acceptance writes (artifact, links, keyword row, epoch); STO-169 names acceptance as the exception |
| 6 | STO-116 lets "any process" delete a generation that is not current. STO-113 renames the new file at step 4 and commits at step 5. A collector in that gap deletes a live new file. Collect only generations below the current one, or add an age guard. | Fixed: STO-116 and STO-282 delete only generations numbered below the current one; a file at or above it is never collected by another process, and only the holder removes leftovers above it at lease start (STO-190 step 6) |
| 7 | Milestones, section 21 against the spec 16 map and D-041. STO-032 (`pending_approvals`) is M1 in the map; section 21 M0 says "registry (except tables of later specs)" and its M1 row omits it. STO-155 (relocation) is M1 in the map; section 21 M1 omits it. STO-154 (graph generation) is M5 in the map; section 21 M5 omits it. STO-320 (Protocols) is M1 in the map, but STO-004 (M0) depends on it. "Base tables through `derived_artifacts`" (M0) contradicts putting `secret_findings`, `tables`, `table_cells` in M1 and `figures` in M7, which sit before `derived_artifacts` in section 5. M0 requirements STO-017 and STO-190 step 6 cite M1 items (STO-116, STO-115, STO-282). `result_cache`, the registry tables of specs 07 and 13, and `schema_migrations` have no milestone in section 21. "Hardened registration of external paths" (M7) is not any requirement. | Fixed: section 21 is now a table of tables and requirements per milestone M0 to M7, covering every table of sections 3 to 5 and every `STO` ID once. `pending_approvals` is in M1 with STO-032 (M0 no longer claims it), STO-155 is in M1, STO-154 in M5, and `result_cache`, the spec 07 and 13 registry tables and `schema_migrations` each have a milestone. STO-017 and STO-190 step 6 no longer cite M1 items (new STO-279 `collect_tmp`, retry rule of STO-140). STO-320 is delivered in parts from M0. "Hardened registration of external paths" removed. The M0 row names the worker loop as a callable and a Python entry point; the `retrellys worker` command is spec 11's, M1 (as the coordinator asked) |
| 8 | STO-101 says one space is `active` whenever dense is on. STO-124 lets `activate_space` succeed only with full coverage. TIR-057 requires dense search on partial coverage during lazy backfill (D-022). Say `ensure_space` creates the first space `active`. | Fixed: STO-101 says `ensure_space` creates the first space `active` with no coverage test (TIR-057); STO-124 applies only to a space that replaces the active one |
| 9 | Section 5 `chunks` puts `native` on the chunk. Spec 01 section 2.3 makes it a placement field. Move it to `chunk_placements`. | Fixed: `native` moved from `chunks` to `chunk_placements` (section 5) |
| 10 | Section 3 says `audit_events`, `spend_ledger`, `budgets` and `snapshots` have "Key, `at`, `body_json` only". Spec 13 section 2 defines typed columns and indexes: `action`, `corpus_uid`, `cost_usd`, and `rev` for the compare-and-set of OPS-004; `budgets` and `snapshots` have no `at`. Say the owner adds columns and indexes. | Fixed: section 3 now says storage defines the key and `body_json`, and spec 13 section 2 defines the typed columns and indexes and adds them in the creating migration |

### Should fix

| # | Finding | State |
|---|---|---|
| 1 | The header omits D-032 (STO-118, `linked_groups`), D-040 (audit, caches, snapshots) and D-018 (STO-270). | Fixed: header now names D-018, D-032 and D-040 |
| 2 | STO-060 omits graph rows and `llm_cache` deletion (DAT-160, DAT-072, step 8). | Fixed: STO-060 now includes graph rows (DAT-072) and `llm_cache` deletion (DAT-160, step 8) |
| 3 | The `secret_findings` key (`source_version_id`, `char_start`) can collide when two rules match at one offset. Add `rule_id`. | Fixed: `secret_findings` key is (`source_version_id`, `char_start`, `rule_id`) |
| 4 | STO-191 says the worker serves "all corpora", but the CLI's `worker [--corpus <id>]...` can restrict it. | Fixed: STO-191 says the worker loop serves every corpus with queued jobs, or only the corpora it is given (`--corpus`) |
| 5 | STO-011 "No tool call writes `data.home`" is true only for MCP tools; the setup skill runs the CLI through a shell (PLG-051). | Fixed: STO-011 says no MCP tool call writes `data.home`; the CLI (user or setup skill) and a hand edit do |
| 6 | STO-019 omits the virtual environment that PLG-033 puts in the plugin data directory. `<data home>/cache/` and `migrate.lock` are missing from the section 2 tree. | Fixed: STO-019 names the launcher's `venv/` (PLG-033); the tree now shows `cache/` and `migrate.lock` (registry, query log, corpus) |
| 7 | STO-253: the query-log backup path is unspecified. | Fixed: STO-253 gives `<data home>/backups/queries.db.v<from>.bak` |
| 8 | STO-015 refuses a taken `corpus_id` but ignores spec 07's `as_id`. STO-033 gives no rule when a re-found `corpus_id` clashes. | Fixed: STO-015 uses `COR_ID_EXISTS` and `as_id`; STO-033 lists a clashing directory as `duplicate_uid` or `id_clash` and does not register it |
| 9 | STO-272 and `secure_delete = ON` claim a purge "leaves no query text in the database file". WAL frames keep old text until a TRUNCATE checkpoint, and EVL-010 `redact_text` is an UPDATE. Add the checkpoint and cover updates. | Fixed: STO-272 and the `secure_delete` row now cover `UPDATE` (`redact_text`), and add `incremental_vacuum` then `wal_checkpoint(TRUNCATE)`, with `wal_pending` while a reader blocks it |
| 10 | Platform claims stated as fact without `[LIT]` or an open point: STO-013 ("unverified" appears inline only); STO-014 `\\?\` behaviour; STO-140 Windows scanner sharing errors; STO-193(b) lock semantics on Windows and POSIX; STO-140 `os.replace` with no fsync of the object (originals are irreplaceable, so fsync before replace); STO-113 fsync and macOS `F_FULLFSYNC`. | Part fixed: STO-140 now fsyncs the temp file before `os.replace`, cites research 04, section 11.3 for the sharing error, and STO-013 cites section 9.1 with its "unverified" status. The other platform claims (psutil type names, `\\?\`, scanner errors, lock semantics, macOS `F_FULLFSYNC`, directory fsync) are recorded: open point 10 |
| 11 | Unmarked thresholds: the 1.2x free space in STO-253, the 50 to 250 ms delay in STO-055, the 50 to 200 ms delay in STO-140, "a day", 4,096 rows, `k' = 2k + 10`, `2 * election_poll_s`, and 50% in STO-340. | Fixed: marked `[CAL]`: 1.2x free space, 50 to 250 ms, 50 to 200 ms, 4,096 rows, `k' = 2k + 10`, `2 * election_poll_s`, 50%, last 100 queries, "twice as long"; "a day" replaced by new key `data.tmp.max_age_hours` (24 `[CAL]`) |
| 12 | Untestable as written: STO-030 and STO-051 ("short": set a `[CAL]` bound); STO-195 "changes nothing the successor would not" (test that the old holder writes zero rows after takeover); STO-052 gives no overrun behaviour at 2 s. | Fixed: STO-030 (100 ms `[CAL]`) and STO-051 (1 s `[CAL]`) have bounds; STO-195 has the zero-rows test; STO-052 states what happens at the 2 s bound |
| 13 | Undefined values: `worker_leases.holder_kind`; `work_items.state` (spec 09 section 4.1 says `pending`, `leased`, `accepted`, `dead`); job priority (specs 04 and 06 say "background" and "normal"; spec 02 has only integers). | Fixed: `holder_kind` is `server` or `worker`; `work_items.state` lists spec 09's four values; `priority` names `normal` = 0 and `background` = -10 |
| 14 | STO-160 has a `dead_letter_count` column, but STO-167 says it counts rows. Choose one. | Fixed: `dead_letter_count` is computed from `dead_letters`, not stored (MST-090 still holds) |
| 15 | STO-190 step 6 "collect_orphans in dry-run safe form" is unclear. | Fixed: STO-190 step 6 now runs `collect_tmp` (new STO-279) |
| 16 | Toggling `data.keyword.trigram` or `split_identifiers` on an existing corpus has no backfill rule; STO-283 rebuilds `chunk_fts` only. | Fixed: new STO-097 records `keyword_options` in `corpus_meta`, enqueues `rebuild_keyword_index` when a configured option differs, and STO-283 rebuilds `chunk_trgm` and drops it when off |
| 17 | There is no error-code table with `retryable` and `hint` (MST-100). Disk-full and corruption are unspecified. There is no logging requirement for lease or epoch events. | Fixed: new STO-287 (error table with kind, retryable, hint), STO-288 (disk full, corruption), STO-289 (logging of lease and epoch events) |

### Notes

- D-029 and MST-020 against one worker per corpus, and no cap on heavy jobs across corpora: recorded as spec 02 open point 11 and owner question 31.
- Spec 09 checked: MOD-152 builds a replacement space and activates it; the first space is the embed job's, through `ensure_space` (STO-101). No change needed.

## Spec 07 - corpora and subscriptions

Reviewer: `spec-reviewer` on Sonnet, 2026-11-16. 45 references checked.
Clean: D-015, D-016, D-024, D-032, D-038, D-039, D-040 and D-041 are implemented
as written; weight and trust are separate; clamp and minimum share are left to
spec 05 (COR-121, QRY-053); the four layers are in D-024 order; the cloud
permission is machine-local and not exported (SEC-177); section 5 matches spec 12
section 5 in name, type, default and writer class apart from must-fix 1; the
`link_groups` approval rule matches master section 11.

### Must fix

| # | Finding | State |
|---|---|---|
| 1 | COR-092 says a project file cannot "set a corpus key", and section 5 says "the project file never supplies corpus keys". The COR-091 whitelist allows `[conflicts] resolution`, a class B per-corpus key (spec 12: "U C P Q"). Name `conflicts.resolution` and `query.depth` as the two exceptions in COR-092 and in the section 5 sentence. | Fixed: COR-092 and the section 5 sentence name `conflicts.resolution` as the one corpus key a project file may supply and `query.depth` as the only other settings key (COR-091, COR-092) |
| 2 | Section 8.2 step 3 (COR-110) removes names from the `exclude` list "of a layer that was added by inheritance". Read literally, the top layer's own `exclude` never applies, and the section 9 example (`exclude = ["scratch"]`) would do nothing. Say "a layer's `exclude` removes those corpora from the entries of lower layers it inherits"; COR-110 needs a case for it. | Fixed: section 8.2 step 3 now says a layer's `exclude` removes the named corpora from the entries inherited from lower layers, excludes accumulate along the chain, and an own entry is never removed; COR-110 has four `exclude` cases; the section 9 example now has `inherit = true` so its `exclude` does something |
| 3 | Access actions (section 13) against spec 10 section 10, API-120 and API-123. Spec 07 lists `expand` and `related` as `see`; spec 10 says `read`. `unsubscribe` (spec 10: `see`) and `corpus_create` (`none`) have no action in section 13. The `link_groups` actions `list`, `suggestions`, `overlap`, `look_alikes`, `demand`, `preview`, `unlink`, `exclude` and `dismiss` have none (spec 10: `see`; `apply`: `write_settings`). One row per tool with every action named; say whether `unlink` and `exclude` on a read-only member are blocked. | Fixed: section 13 is now one row per tool (with every `link_groups`, `job_cancel`, `snapshot` and `config` action named) and agrees with spec 10 section 10 for all 44 tools: `expand` and `related` are `read`, `unsubscribe` is `see`, `corpus_create` is `none`; COR-301 says `unlink`, `exclude` and `dismiss` are not blocked on a read-only member and `apply` is; COR-307 makes the agreement a test |
| 4 | Milestones against the spec 16 map. COR-084 is M1 in the map but requires a brief card with "first 5 topics, `date_range`", which come from the stored card (COR-080 to COR-083, M2); section 17 says M1 `corpus_list` returns "live counts, formats and the description". COR-063 is M4 in the map and absent from section 17. COR-050 (linked group membership) sits in the map's M1 range 001-062, but groups are M5 in section 17. | Fixed: section 17 says what each milestone delivers of COR-084 (M1 live part and live-field brief card with `card_reason = "not_built"`; M2 topics and `date_range`), COR-063 (M2 refusal; M4 completion through elicitation) and COR-050 (M5); the M1 `corpus_list` claim no longer promises formats. Spec 16 map rows change (see "Needed in other files") |
| 5 | Project-file notice code across specs. CFG-201 expects `CFG_KEY_IGNORED` for a forbidden key in a project file; COR-091 and SEC-192 say `COR_PROJECT_KEY_IGNORED`. COR-091 is silent on a whitelisted key with a bad value such as `depth = "deep"`; CFG-114 gives `CFG_KEY_IGNORED`. State one code for unknown keys and one for bad values, and make spec 12 follow. | Fixed: COR-091 keeps `COR_PROJECT_KEY_IGNORED` for a key the file may not hold and uses `CFG_KEY_IGNORED` (layer `project`, reason `invalid_value`) for a whitelisted key with a bad value; COR-120 uses the same notice for a bad stored layer value; COR-402 points to it. CFG-201 needs a change (below) |

### Should fix

| # | Finding | State |
|---|---|---|
| 1 | COR-064: "leave or set `unset`" is untestable. Spec 15 says the value is "reset to `unset` on import, restore of a bundle, or registration". State one outcome per operation. Spec 15 never names `set_cloud_permission(corpus, value, decided_by)`, and the `decided_by` values are undefined. | Fixed: COR-064 gives one outcome per operation (import creating a corpus, registration, `rediscover_corpora`: `unset`; snapshot restore and import with `replace`: unchanged), names `set_cloud_permission(corpus, value, decided_by)` and defines the `decided_by` values `prompt`, `approval`, `cli`, `configure`, `system` |
| 2 | COR-030 and COR-042: rename and delete touch only the `corpus` field of entries. A profile's `exclude` list also holds corpus ids (section 4), and step 3 compares ids before alias resolution. Rewrite or purge `exclude`, or resolve aliases first. | Fixed: COR-030 rewrites and COR-042 purges profile `exclude` ids, and section 8.2 step 3 compares ids after alias resolution (this covers the project file, which no tool can rewrite) |
| 3 | Weight and tier validation. The section 9 comment says "number above 0", COR-120 says 0.1 to 10. COR-120 says "`COR_WEIGHT_INVALID` or `COR_VALUE_INVALID`" without saying which applies. The `subscribe` error list has no code for an unknown tier. Nothing says what happens to an out-of-range weight or tier read from a project file, profile or default. | Fixed: section 9 comment says 0.1 to 10; COR-120 gives `COR_WEIGHT_INVALID` for a bad weight and `COR_VALUE_INVALID` for an unknown tier (added to the `subscribe` error list); a bad stored value takes the default with a notice. The stored-layer rule is also open point 10 for confirmation |
| 4 | CFG-206 and API-123 cite COR-303 for "a `read_only` rule never blocks a write of an `access.corpora.*` key"; COR-303 does not say so. Section 13 puts `config` writes under `write_settings`, and COR-301's hint tells the user to clear the rule through `config`. Add the exception to COR-303. | Fixed: COR-303 now says a `read_only` rule never blocks a write of an `access.corpora.*` key and that other `config` writes of a read-only corpus are blocked, so CFG-206 and API-123 cite correctly |
| 5 | Section 5, `conflicts.*`: "Affects queries: yes" for the whole group, but spec 12 marks `conflicts.verdict_cache` and `.ruling_quote_chars` as `n`, which changes when COR-061 raises the epoch. | Fixed: the section 5 `conflicts.*` row says "yes, except `conflicts.verdict_cache` and `conflicts.ruling_quote_chars`" |
| 6 | Unmarked numbers: `top_entities` "10"; "fewer than 3 characters" (helper 1); "at least half of their chunks" (topic merge); "five heaviest context words"; "at most 20 flagged names" (COR-240); "at most 20" support links (COR-080); "first 5 topics" (COR-084); "top 10" and "up to 10 shared names" (helpers 3 and 4). | Fixed: every listed number now carries `[CAL]` (`top_entities` 10, 3 characters, half of chunks as 50%, 5 context words, 20 flagged names, 20 support links, first 5 topics, top 10 in helpers 3 and 4, up to 10 shared names, and the 100-character `task` limit) |
| 7 | COR-100: `agent.task` is in `ServerContext`, but section 7 gives no source for it. | Fixed: `agent.task` leaves `ServerContext`; COR-100 says it is the per-call `task` parameter of `search` (API-071, EVL-002) and null when absent |
| 8 | `subscriptions.project_file.enabled = false` should give status `disabled`, but no requirement says so. | Fixed: new COR-098 gives status `disabled`, no layer, no notice when `subscriptions.project_file.enabled` is false |
| 9 | COR-402: "Each appears once per session" conflicts with COR-113 (once per corpus). `COR_LINK_APPLIED` is a result notice, not a repeating one. | Fixed: COR-402 says once per session per corpus named, once per pair for `COR_LINK_SUGGESTED`, and that `COR_LINK_APPLIED` is a result notice returned on every successful `apply` |
| 10 | COR-122 cites "pitfalls B2 and B5". Only B5 (security) supports the cap; B2 says a trust prior must never delete the lower-trust claim. | Fixed: COR-122 cites pitfall B5 only and adds that the cap never removes a corpus or claim (CFL-117) |
| 11 | `link_suggestion_count()` is named only here; specs 11 and 13 cite "spec 07 section 12.2" instead. Spec 16 RDM-151 cites COR-231 for "needs a preview and approval"; the preview rule is in COR-230 and COR-235. Reserved ids `all`, `default` and `none` are defined only in this file; the master gives only the slug pattern. | Fixed: COR-205 defines `link_suggestion_count`, COR-014 the reserved ids; spec 11, spec 16 (RDM-151) and the master's `corpus_id` row now cite them |

## Spec 05 - query pipeline

Reviewer: `spec-reviewer` on Sonnet, 2026-11-16. About 115 references checked.
Clean: the RRF formula, the clamp, `ln(w)`, the price arithmetic, the stage names
against CFL-004, and all section 18 keys against spec 12 section 5.5; the roadmap
rows for M2 to M6 match section 19.

### Must fix

| # | Finding | State |
|---|---|---|
| 1 | Section 10.1 step 8 and QRY-124 never fill `content_notice` (MST-203, SEC-015). Add it to every package, `related` included. | Fixed: `content_notice` is filled on every package, `related` and abstentions included (QRY-127, 10.1 step 8, QRY-124) |
| 2 | QRY-124 says "compact form carries only master 8.1 fields". Step 7 sets `truncated: true` and step 5 sets `derived_kind` and `grounding`; spec 10 section 6.2 puts both in the compact form; spec 08 section 11 adds `withheld` to the compact form under `strict`. Reword QRY-124. | Fixed: QRY-124 now lists the compact additions of spec 10 section 6.2 (`truncated`, `derived_kind`, `grounding`, `grounding_total`), `withheld` under `strict`, `content_notice`, `answer` and `trace` |
| 3 | QRY-094, QRY-210, QRY-213 and spec 10 use `chunk_id` lists only. The `Candidate` of spec 04 has no `chunk_id` for `artifact` or `point`, and TIR-053 puts `table_summary` and `figure_description` artifacts in the base lists. State the id used for them, and make spec 14 (EVL-043, `query_result`) agree. | Fixed: QRY-094 defines one item id (`chunk_id`, or `artifact_id` for base-list artifacts); spec 10's `ranked_by_tier` and spec 14's `query_result` now use it |
| 4 | Signals against TIR-105. QRY-070 `lex_dense_overlap` is "top 10"; TIR-105 divides by the shorter list and gives null if either list is empty. `top_bm25` is "0 when empty" here and null there. Section 7.2 never says a null signal cannot fire. The "too short" minimum for `dense_spread` is undefined, and "among candidates" should be "dense list". When `multi_phrasing` also runs, say which `RetrieverResult.stats` is used. Say who computes the rerank fields for the joint pool, since TIR-093 is stateless. | Fixed: 7.1 rows `dense_spread`, `top_bm25`, `lex_dense_overlap` follow TIR-105 (null, shorter list, dense list, minimum of 10); QRY-074 (null cannot fire, one cold-start exception); QRY-077 (stats of the original query's run; rerank fields computed here from the joint rerank); 7.2 cold rule uses `lexical_count` and `dense_count`; QRY-071 |
| 5 | QRY-080 says confidence is `strong` or `none` only when signals are off. QRY-079 still lets `few_results` and `partial_index` make it `weak`. Pick one. | Fixed: QRY-080 now evaluates no reason when signals are off, so the level is `strong` or `none` only, as open point 6 already said; `partial_index` is still shown by `TIR_DENSE_PARTIAL`. Owner can confirm under open point 6 |
| 6 | QRY-122 serves later pages from the cache entry. QRY-184 says "Nothing depends on the cache". `query.cache.enabled = false` and QRY-182 (explain, time limit) leave no paging. Say so in QRY-184 or give paging its own state. | Fixed: paging has its own state, the session's kept packages with their ranked list (QRY-122, QRY-140); QRY-184 now says so. Works with the cache off, with explain and after the time limit |
| 7 | QRY-044 skips the step on an `unset` permission; D-039 and spec 15 section 9.2 step 5 say ask first. It also skips on `local_only`, where TIR-006 and SEC-172 use a local model if assigned. It ignores the call class (query-only calls never prompt, spec 15 section 9.1). The 45 s prompt wait against QRY-006's 60 s is not handled. | Fixed: QRY-044 rewritten to spec 15 section 9: call class (query-only never prompts), `unset` asks first, `local_only` uses a local model when assigned, 45 s wait counted against `query.max_ms` and not started when less time remains, `pending` notice, order before cost (SEC-179); QRY-041, QRY-006 and the 11.1 row follow |
| 8 | Spend. QRY-170 says the $0.40 path "needs a caller `budget_usd`", but QRY-040 clamps that to 0.10. QRY-162 gives synthesis its own 0.10, so it is unclear whether `budget_usd` reaches it, and whether `budgets.query.max_usd` (OPS-061) caps steps plus synthesis. Stage 12 and 5.1 let `conflicts.detection = llm` (a judge call, CFL-043) run at `auto` with allowance 0. Say how judge spend meets QRY-041. | Fixed: QRY-045 states one ceiling (`budgets.query.max_usd`, `max_llm_calls`) over steps, classifier, judge and synthesis, with the arithmetic at defaults; QRY-040, QRY-041, QRY-042, QRY-162 follow. The $0.40 example is corrected in QRY-170: a caller `budget_usd` is clamped to 0.10 and does not reach synthesis; it needs both `query.answer.max_usd` and the ceiling raised. Judge: open point 12 |
| 9 | Markers. QRY-052 marks `rrf_k` 60 `[LIT]`; TIR-070 marks it `[CAL]`, and research 01 section 2.2 cites only a blog. `cold_start_queries` 100 is `[LIT]` "D-036 and research 05 6.3", which are a decision and a design proposal, not evidence. Use `[CAL]` for both. | Fixed: `rrf_k` and `cold_start_queries` are `[CAL]` in QRY-052, 7.2 and section 18, with the reason stated |
| 10 | Cache key. `result_size` is missing from the key and from the excluded list, but conflict records for `result_size + slack` items are stored. The cloud permission is also missing. QRY-182 does not exclude results that carry `QRY_BUDGET_EXHAUSTED` or `QRY_CLOUD_NOT_PERMITTED`, so a degraded answer can outlive its cause. | Fixed: the key now holds `result_size` and each corpus's cloud permission with `privacy.cloud_policy`; QRY-182 excludes results carrying budget, permission, time or consent notices (listed) |
| 11 | QRY-210 and QRY-211 name `log_query(record)` and `maybe_shadow(query_id, ranked_by_tier)`; spec 14 defines neither. `deeper_request` here uses `requery_window_s` (90 s) and "expand at level 2 or 3 ... on one of its items"; spec 14 section 3.2 uses `engagement_window_s` (600 s) and records the event on query A. The "its items" case cannot be known at query time. QRY-072 keeps no vectors, so the cosine arm of `reformulation` is impossible. | Fixed: `deeper_request` and `requery` follow spec 14 section 3.2; spec 14 now names `log_query` and `maybe_shadow` (EVL-001, EVL-040) |
| 12 | Stage 6 cites spec 04 section 2.2, whose last paragraph still says the base pipeline is "`hybrid` followed by `rerank`". QRY-055 defines the pool through `tiers.t2.rerank_n`, so at T1, at `fast` or with no reranker the pool and floor are undefined, and the floor has no effect (M1 lists it). `tiers.t1.rrf_k` is a per-corpus key, so QRY-052 must say whose value applies across corpora. | Fixed: QRY-055 defines the pool only when a rerank runs; QRY-052 says whose `rrf_k` applies; spec 04 section 2.2 no longer says the base pipeline reranks. The no-floor reading is open point 10 and owner question 34 |
| 13 | QRY-042 says `needs: budget`; QRY-095 gives `budget_usd`. QRY-095 also omits `no_communities`, a reason TIR-008 allows retrievers to return. | Fixed: QRY-042 uses `needs: budget_usd`; QRY-095 adds reason `no_communities` and `needs: cloud_permission` |
| 14 | `strict` and `withheld` get no requirement. Missing: where withheld claims leave the list (before `result_size`?), their effect on `contributed`, the evidence label numbers, the cache value, the answer input (QRY-163) and the log. | Fixed: QRY-128 gives the mechanics of `strict` as spec 08 drafts them: where claims leave the list, labels, `contributed`, token count, cache value, answer input (QRY-163) and the log |
| 15 | Section 10.1 steps 3 and 7. Step 3 takes `result_size + slack` items "at most `conflicts.top_n`", which CFL-001 reads as the first N overall. Step 7 fills to the token budget with no `result_size` cap. Say what the token budget counts (conflicts, notices, `deeper`?). | Fixed: 10.1 step 3 reads CFL-001 as the first `conflicts.top_n` of the whole sequence; step 7 caps items at `result_size` and says the budget counts the whole package except `answer` and `trace`; step 8 defines `contributed` |
| 16 | Section 5.1 `fast` row omits CFL-166's "unless the call names a level". | Fixed: the 5.1 `fast` row says "unless the call names a level" |
| 17 | M1. Spec 08 delivers `analyze`, collapse and `choose_document_date` in M2 (CFL-006, build steps 1 to 3). Spec 16 puts QRY-120 to QRY-161 (so QRY-123 and `doc_date`) in M1. Section 19 is silent on the M1 stand-in. Fix section 19 and the map. | Fixed: section 19 lists the M1 stand-ins (no `analyze`, no collapse, plain highest-confidence `doc_date`) and what M2 adds; the spec 16 map changes are listed below |

### Should fix

| # | Finding | State |
|---|---|---|
| 1 | QRY-041: build `Budget` as TIR-009 does, include `max_ms` and "ceiling 0 = none" (OPS-053), and name `OPS_QUERY_BUDGET_CAPPED`. | Fixed: QRY-041 builds `Budget` as TIR-009 (with `max_ms`, ceiling 0 skipped) and names `OPS_QUERY_BUDGET_CAPPED`; QRY-040 notes ceiling 0 |
| 2 | QRY-064 (g) says "a `derived` candidate". Say `point`, and say which bar the report `artifact` candidates face. | Part fixed: QRY-064 (g) now says `point`, and says base-list `artifact` candidates face bars (a) to (d); the bar for report artifacts of `global_search` is open point 11 |
| 3 | Stage 11 and 10.1 step 2 both run parent expansion. | Fixed: parent expansion runs once, in stage 11; 10.1 step 2 now says so (the step number is kept because spec 10 cites steps 4 and 7) |
| 4 | QRY-051 passes `as_of` through "version set"; spec 04's request has an `as_of` date plus `filters`. Say which. | Fixed: QRY-051 passes the `as_of` date and, with it, the QRY-054 version set as a `filters` entry. Spec 04 should name that filter |
| 5 | Configuration keys. `query.answer.check` needs its enum (`citations`, `nli`). The `related` values (k 5, 8 terms, 2 per source), the NLI 0.5, the 8,000 margin, the 4 characters per token and the 0.9 cap have no keys in section 18 or spec 12. | Fixed: section 18 gains the enums and seven keys (below) |
| 6 | QRY-212 returns bare `not_available`; MST-101 requires a prefixed code. | Fixed: QRY-212 returns the error `QRY_NOT_AVAILABLE`, added to QRY-201 |
| 7 | QRY-079: the final list spans corpora, so say whose thresholds `low_score` and `small_gap` use. QRY-093 lists `rerank` as a stage "whose own candidate list held it", but it makes no list. | Fixed: QRY-079 uses the thresholds of the top item's corpus, evaluates `small_gap` only when the first two items share a corpus; QRY-093 no longer lists `rerank` as a list |
| 8 | QRY-186 and QRY-187: say whether cached conflict records are returned. Skipping analysis drops conflict flags (D-003, D-013). | Fixed: QRY-187 serves the earlier entry's conflict records with its list |
| 9 | The closing heading "specs not yet written" is stale. | Fixed: the section 20 closing paragraph is now "Interfaces this file calls in other specs" and names the real functions and IDs |
| 10 | Spec 14 cites "QRY section 6" twice; the signals are in section 7. | Fixed: spec 14 now cites QRY section 7 in both places |
| 11 | Section 16 does not say a hidden and a missing corpus give the same error (COR-300). | Fixed: section 16 `search` uses `COR_CORPUS_NOT_FOUND` for a missing or hidden corpus (one code, message, hint) and `QRY_CORPUS_NOT_SUBSCRIBED` only for a visible corpus that is not subscribed |
| 12 | The `multi_phrasing` run in stage 6 is not signal-gated; it rests on caller phrasings. Say so against D-036. | Fixed: QRY-097 says caller phrasings run without a signal, because the caller chose them (D-036 requires a signal for steps this file chooses) |

## Spec 06 - escalation and diagnostics

Reviewer: `spec-reviewer` on Sonnet, 2026-11-16. About 45 references checked.
Clean: the `escalation.*` keys and defaults match spec 12 section 5.6; tool names,
access and approval match master section 11 and spec 10; audit events match the
spec 13 table; cross-references to QRY-070, 073, 075, 212 and 213, TIR-041, 175
and 190 to 192, COR-064, OPS-030, 035, 038 and 081, and EVL-096 and 097 exist and
say what is claimed.

### Must fix

| # | Finding | State |
|---|---|---|
| 1 | ESC-003, ESC-180, ESC-134. ESC-003 cites COR-061, which is `corpus_configure`'s transaction, and COR-060 makes that tool refuse `tiers.*`. Spec 07 section 5 lists `tier_set` as the only writer of `tiers.tier`, but automatic trials, demotions and suppression are not `tier_set`. `tier_set` with `repin` also writes `tiers.pin`, yet ESC-180 says "`tier_pin` writes `tiers.pin`. No other tool writes them" and spec 07 names only `tier_pin`. Name the engine's internal write path in both specs, and add `tier_set` as a writer of `tiers.pin`. | Fixed: ESC-003 names the engine's write path (the settings write of COR-062, not `corpus_configure`) and lists the writers; ESC-180 adds the engine as a writer of `tiers.tier` and `tiers.switches.*` and `tier_set` with `repin` as a writer of `tiers.pin` (ESC-134). Spec 07 must say the same (see "Needed in other files") |
| 2 | Section 5.2 `rerank_headroom`, ESC-040. Headroom is defined over the "fused top 50", but QRY-213 `retrieve` returns the top 20 and spec 09's default reranker is "top 20 only". ESC-040 times "200 pools of 20". A pool of 50 takes about 550 s, which is `cpu-heavy`, not `free`. Make the pool and the interface agree. | Fixed: the `rerank_headroom` pool is the fused top 20 and the target is the top 5, matching QRY-213 and spec 09; ESC-040 now times 200 pools of 20 at 150 to 212 s from the measured 37 to 53 ms per pair, `free`, with the class following the job estimate |
| 3 | ESC-053, ESC-055, ESC-060. Interleaving has no minimum sample: three wins in three non-tied queries give a Beta(4,1) lower bound of about 0.56, above 0.5, so the verdict is `proven`. Spec 14 (EVL-052) uses an exact sign test. Add a minimum non-tied count, or use the sign test. | Fixed: interleaving uses spec 14's exact sign test (ESC-055, ESC-053) with a floor of `escalation.proof.min_nontied` (30 `[CAL]`); the Beta posterior is dropped for interleaving (ESC-060) |
| 4 | ESC-082. The coverage filter ("only queries on which asset coverage was at least 0.8") cannot be built from `tier_contribution(corpus, tier, since, level, by_shape)`, which has no coverage input; `build_progress` gives current coverage only. Use a `since` equal to the time coverage first reached 0.8, or ask spec 14 for a filter. | Fixed: ESC-082 and the trial record: `coverage_reached_at` is set at the first review where coverage is at least 0.8 and `since` becomes `max(entered_at, coverage_reached_at)` (ESC-051); the coverage figure is defined (smallest built share, T2 = 1). No spec 14 filter needed |
| 5 | ESC-110, section 3.2 and section 12 against the section 10 kinds. Under advisory, "cheap promotion (trial)" and "suppression" become recommendations, but there is no `suppress` kind, and a cheap `promote` before any trial has no proof, which ESC-110 requires. Add kinds `trial` and `suppress`, and extend ESC-110. | Fixed: record kinds `trial` and `suppress` added; ESC-110 says which evidence creates each kind and that a cheap tier in advisory mode gets `trial` before any proof; section 12 table uses the kinds; ESC-080 and ESC-120 say advisory mode makes a recommendation |
| 6 | ESC-055 against ESC-094. The verdict words clash: `unproven` and `not_proven`. `inconclusive` has no rule, and `conflicting` is not in the pilot set. Use one vocabulary. | Fixed: one vocabulary `proven`, `disproven`, `unproven`, `conflicting` (ESC-055); `not_proven` is gone from ESC-094 and ESC-095; labels `tie`, `not_worse` and `inconclusive` pass neither bar; a pilot has one source, so never `conflicting` |
| 7 | ESC-114, ESC-115, ESC-116. `cancel` sets `deferred`, but "the recommendation stays open". Nothing exits `deferred`. While an approval is pending the state is undefined, and the recommendation can expire under a pending approval. Give each state an entry and an exit. | Fixed: section 10 has a state table with entry and exit for every state; new state `pending_approval` (no expiry, no supersession); `deferred` has an exit; `approved` can fall back to `open` on an apply error (ESC-114 to ESC-116) |
| 8 | ESC-061 replay gaps. ESC-031 and ESC-120 give no Wilson level (`tier_contribution` defaults to 0.95; EVL-090 uses alpha 0.05). The `stability` probe gives no seeds and no `resolution_factor` for `partition_communities` (TIR-175). The Beta quantile has no tolerance. The probe bars do not say whether a point value or a bound is compared; T5 needs the walk's contribution "above" 0.02, while ESC-120 uses an upper bound "below" it. ESC-051 sums `by_shape` counts although ESC-031 counts `also` shapes, so a query is counted twice. It is unclear whether `sufficient.shadow` applies after the shape restriction. | Fixed: Wilson level fixed at `1 - evaluation.stats.alpha` and display only (ESC-031, 5.2); demand and probe bars compare point values (ESC-032, 5.2 note); stability seeds, `resolution_factor`, level 0 and NMI form given (5.2 step 3); Beta quantile by bisection to 1e-9 with a conservative end (ESC-060); shadow counts use `n_higher_helped` and `n_no_gain` summed by primary shape and `min_informative` is tested after the sum (ESC-051); T5 walk bar is a point value at least `max_marginal` (5.2); ESC-061 stores every input, level, seed and compared value. Needs spec 14 to key `by_shape` on the primary shape |
| 9 | ESC-020, ESC-022, ESC-117. A lazy `tier_set` to T3 or T5 enqueues no job, so its cost class is `free`: no consent screen, against ESC-020 and master 6.1. ESC-117 says "full build", but D-022 makes lazy the default. Define the class for a tier change that enqueues nothing, and say which jobs a lazy approval enqueues. | Fixed: ESC-022 sets the class of a tier change as the highest of its jobs and, for a change that turns on `enrich.context_prefix`, `graph.llm_extraction` or `summaries.community_reports`, the class of ESC-118; new ESC-118 states `operation = tier_change`, the class (`paid`, `delegated` or `cpu-heavy` by role), that the tier_set approval is the question for a local model, and that a lazy approval covers the tier write only and enqueues nothing; ESC-117 no longer says "full build". Needs spec 13 to accept the operation |
| 10 | ESC-120. Spec 14 offers marginal contribution per tier (EVL-045, section 4.4), not per switch; TIR-273 counts per retriever and tier. There is no per-switch interface for `graph.walk`, `query.iterative` and the rest. Name the interface, or request one. | Fixed: ESC-120 calls `switch_contribution(corpus, switch, since)`, which spec 14 section 4.4 now defines |
| 11 | Roadmap. The spec 16 map puts ESC-073 to ESC-089 in M3, which includes ESC-081 (T4 trial); section 20 puts T4 trials in M5. Split the range. | Fixed: ESC-081 (T4 trial) is M5 in section 20 and in the spec 16 map |

### Should fix

| # | Finding | State |
|---|---|---|
| 1 | ESC-182: "no approval beyond the tool's own" is unclear for a tool that needs approval on each call (API-090). Say `dry_run` raises no consent screen but the per-call approval still applies. | Fixed: ESC-182 says `dry_run` raises no consent screen and no `request_consent` call, and the per-call approval still applies |
| 2 | Section 17 `tier_set` inputs omit `force`; spec 10 has it, and `ESC_T0_TOO_LARGE` mentions it. | Fixed: section 17 `tier_set` inputs list `force` |
| 3 | ESC-051 says counts are "derived as help_rate times n_informative"; spec 14 returns `n_higher_helped` and `n_no_gain`. | Fixed: ESC-051 reads `n_higher_helped` and `n_no_gain` directly |
| 4 | Feasibility. EVL-040 samples 5%, so 30 informative shadow runs need 600 or more queries; the 30-day `max_days` of ESC-083 then ends most trials as `unproven`. Say what evidence a trial can realistically get, or raise sampling during a trial. | Part fixed: ESC-083 states what a trial can realistically get (about 600 queries for 30 informative runs at 5 % sampling) and that evidence keeps accruing after `unproven`; raising the sampling rate is left, Recorded: open point 13 |
| 5 | Missing markers: the "90 days" of ESC-101, the top-50 and top-5 pool cut-offs, `degree3` ("more than 3"), the $0.58 T5 pilot figure. Weak `[LIT]`: "1.1 s per 20 pairs" is a measured, extrapolated figure for one model; cold start 100 is research 05's own proposal; the 0.5 interleaving bar is a mathematical null. Research 05 proposes bars of +3 and +1 points on a win-rate difference, while the spec uses 0.10 and 0.05 on the help rate: note the divergence. | Fixed: `[CAL]` added to the 90 days of ESC-101, the top-20 and top-5 cut-offs, the degree cut-off and the $0.58 figure; the 1.1 s figure is relabelled `[CAL]` with the 37 to 53 ms measurement; the cold-start 100 is relabelled `[CAL]` (value fixed by D-036); the 0.5 interleaving bar is replaced by the sign test; ESC-055 and section 18 note the divergence from research 05's +3 and +1 points on a win-rate difference |
| 6 | ESC-102 is undefined when the denominator is 0 or less (only ESC-103 handles that); `g` comes from pilot sources only with no scaling to all queries; `refresh_per_day` and `rate` are not defined. | Fixed: ESC-102 now handles a non-positive `g * v - c_q`; `g` is stated to hold for queries that hit the lazy build's sources and `Q*` and `rate` count only those; `refresh_per_day` is the monthly refresh over 30 |
| 7 | ESC-092: the metric is `hit@10`, while spec 14's default is `ndcg@10`, and ESC-054 names no metric. Replay (b) is not said to be `local_only`. | Fixed: ESC-092 says the `hit@10` override of spec 14's `ndcg@10` is deliberate and why; ESC-054 names spec 14's default metric; replay (b) is `local_only` |
| 8 | The T4 preset turns on `query.community_pass`, a paid query step. Say it runs only under `deep` or a budget (OPS-061). | Fixed: ESC-080 says `query.community_pass` runs only under `deep` or a budget (QRY-041, OPS-061) |
| 9 | The transition table lacks rows for ESC-131 (mode change), ESC-133 (pin), a failed pilot, and approval of `demote` and `leave_t0`. `unproven` has no record field. Whether a T4 trial can start while a T3 recommendation is open is undefined (ESC-071). | Fixed: transition rows added for a failed pilot, a mode change, a pin, approval of `demote` and of `leave_t0`; `unproven` has a record field and `trial.outcome` values; ESC-071 says an open lower-rung recommendation blocks a higher-rung trial or pilot |
| 10 | ESC-010 has no validation for inverted `promote_min_help` and `demote_max_help`. ESC-125 `drop_assets` before M4 should be refused under ESC-184. | Fixed: ESC-010 refuses inverted bars with `COR_VALUE_INVALID`; ESC-125 and ESC-184 refuse `drop_assets` and `pilot` before M4 |
| 11 | ESC-003 writes `eval_records` in the same transaction as settings. STO-053 lists settings (COR-062) as writable by any process, but not `eval_records`. | Fixed: ESC-003 says any process makes the write; STO-053 now lists the escalation rows |
| 12 | The job kinds `escalation_review` and `tier_probe` appear in no other spec. | Fixed: specs 02 and 13 now name the job kinds `escalation_review` and `tier_probe` |
