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
| 01 | 2026-11-16 | 8 | 13 | All 8 must-fix and all 13 should-fix findings fixed on 2026-11-16 |
| 03 | 2026-11-16 | 8 | 22 | Findings recorded; fixes not yet made |
| 08 | reviewer dispatched 2026-11-16 | | | Dispatch again if no findings section exists below |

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
| 1 | ING-142 packs table rows to `ingest.chunk.target_tokens`; section 11 step 9 says a table that "fits the hard maximum is one chunk, even above the target". Exempt tables from step 9, or say step 8 wins. | open |
| 2 | ING-092 and ING-094 apply to `skip` mode, but section 7, ING-093, spec 01 section 2.1 and SEC-074 say `skip` leaves no version. Limit both to `report` and `mask`; in `skip`, findings go in the run report only. | open |
| 3 | ING-144 and step 8 make the table summary a derived artifact (MST-066). D-037 says "one summary chunk plus row-group chunks". The file does not say it differs from D-037 and "Open points" does not list it. | open |
| 4 | ING-002 and ING-003: `processed` means steps 3 to 7 committed and `indexed` means step 8 done, but ING-003 commits steps 3 to 7 and the step 8 keyword rows in one transaction, so after a crash the two states cannot be told apart. | open |
| 5 | ING-090 cannot be met in the stated order: it scans titles, date `raw_text`, table cells and captions and says no unmasked text is persisted, but those values come from steps 5 and 6, after scan step 3. Say the mask is applied to each value when it is produced, before any write, and name what is scanned. | open |
| 6 | ING-352 claims a full error list but omits `ING_TOKENIZER_MISSING` (section 11 step 1; OPS-136) and `ING_ROOT_NAME_FIXED` (ING-014). The `ingest` error list in section 18 omits both, and spec 10 copies the omission. | open |
| 7 | ING-181 source (4) `ingest.scope.defaults` duplicates `conflicts.scope_defaults` (CFL-015 source 4; spec 12). Two keys hold one concept. | open |
| 8 | Chunk `block_type` is undefined for formula chunks (step 8; not in spec 01's enum) and for a text chunk that mixes paragraphs and lists (step 10). | open |

### Should fix

| # | Finding | State |
|---|---|---|
| 1 | ING-001 reverses scan and parse for execution but D-037 lists scan before parse; not in "Open points". | open |
| 2 | Section 9.1: `tables` is on everywhere; D-037 says "on when a layout parser is installed". Record the wider reading in "Open points". | open |
| 3 | ING-045: "identifiers do not change" is wrong for chunk ids (the chunker version is part of `chunk_id`, ING-207, ING-208). Say "source and version identifiers". | open |
| 4 | Section 11 steps 2 and 5 do not say whether sections nest; define chunking sections as the text between consecutive headings. | open |
| 5 | ING-006 gives no notice code though MOD-075 cites "the notice of ING-006" (MOD-154 raises `MOD_EMBED_TRUNCATION`); ING-006 names no call to spec 09 (`pick_embedder`, MOD-070). | open |
| 6 | ING-153 against the layout extra row ("OCR of scanned pages"): say which applies when layout is on and OCR is not installed; define a PDF with some scanned pages and when `parse_status = partial` is set. | open |
| 7 | ING-121 allows MIT, BSD, Apache-2.0, CC0; SEC-301 also allows ISC and PSF. Open point 1 plans `httpx`, which pulls in `certifi` (MPL-2.0, from the reviewer's own knowledge), against ING-122's MPL stance. | open |
| 8 | ING-041: "at least 20" does not say what is counted and has no key. | open |
| 9 | ING-013 and section 4 step 5: a deleted single `file` root is "missing", so `unavailable` and never `removed`. Define it. | open |
| 10 | ING-012: ownership is "the root declared first"; nothing says what happens when that root is removed or reordered. | open |
| 11 | ING-032: a dry run for a URL without validators needs a full fetch, but the text allows only conditional requests. | open |
| 12 | ING-290: no time estimate exists for a first run (ING-032 needs a previous run report). | open |
| 13 | ING-274: "once a day" has no trigger when no daemon runs (MST-020). | open |
| 14 | Section 8.3: no extension-to-`format_id` table and no `code:<language>` list; spec 05 relies on "source-code extensions of spec 03". | open |
| 15 | ING-141: no escaping for `|` or newline inside cells; ING-144 gives no summary template, so output is not deterministic. | open |
| 16 | ING-095: "affected chunks" is undefined; the step where the injection check runs is not named. | open |
| 17 | Step 6 says "`pysbd` when installed" but `ingest.chunk.sentence_splitter` defaults to `builtin`. | open |
| 18 | `[CAL]` values with no key: ING-071 timeouts, the ING-041 minimum, ING-114 numbers, ING-172, ING-245, ING-251, ING-350. Numbers with no marker: ING-114 "minimum 5 pages" and "120 characters", ING-161 (1980, 0.1), ING-170 "120", ING-172 "200 / 5,000", ING-183 "64 / 50", ING-350 "100", "at most 10 %" in the key table. | open |
| 19 | `ingest.chunk.target_tokens` 350 is marked `[LIT]`, but research 04 section 4.1 calls its values starting points. Mark it `[CAL]`. | open |
| 20 | Header and section 22 omit specs 09, 07 and 13 as dependencies. | open |
| 21 | ING-001, ING-200 and ING-333 are untestable as written. Suggested for ING-001: "In every document's events, `parse` starts before `scan`." For ING-200: "Fixture documents produce the expected chunk boundaries." | open |
| 22 | ING-093: a `skipped_secret` file is a changed file on every sync, so it is parsed again each time. Record it as ING-046 does. | open |

### Notes

- Spec 13 cites ING-350 for `document_remove` selectors; ING-350 is about `document_list` paging.
- `sync` can remove sources without approval while `document_remove` needs it; ING-041 is the only guard (owner question 15).
- ING-011 folds case on Windows; a corpus imported to Linux then joins a case-folded path to a case-sensitive file system.
- SEC-092 sets `ingest.limits.max_archive_*`, which this file's key table does not mention.
- The file is 530 lines against the 250 to 450 guide.
