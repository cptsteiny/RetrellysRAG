# Fixes to spec 03 for the review `p2-ch093-098.md`

Change: CH-100 (row to be added by the coordinator). File: `docs/specs/03-ingestion.md`, header
`Last changed` 2026-12-14 (CH-100). F8, F11, F12 and F13 were fixed in specs 04 and 11 by CH-099
and are not covered here. New requirement: **ING-204**.

| Finding | What changed |
|---|---|
| F1 | New row **ING-204** in section 11, after ING-203 (spec 16 places ING 181-311 in M1; 204 was never used). It states that `ingest.chunk.target_tokens` and `ingest.tables.wide_columns` are at least 1 (write refused with `CFG_VALUE_INVALID`, ignored at load as CFG-110 says), and the cross-key rule `min_tokens` ≤ `target_tokens` ≤ `max_tokens` under CFG-103 on the effective values: a write of any of the three keys that breaks it is refused with `CFG_VALUE_INVALID`; at load the values of all three keys from the highest layer that sets any of them are ignored (one `CFG_KEY_IGNORED`, reason `invalid_value`, per key that layer sets), the layers below supply them, and the step repeats layer by layer until the rule holds (the built-in defaults keep it). Includes a "Test:" sentence. The settings-table cells for `target_tokens`, `max_tokens`, `min_tokens` and `wide_columns` now point at ING-204. CFG-103's "both keys" wording in spec 12 is not edited; ING-204 states the three-key reading. |
| F2 | ING-019: an `assumed` rule is probed again each time discovery reaches the root (a `sync` or an `ingest` call), before any source of that run is recorded. A probe reaching step (1) or (2) replaces the record (`probed` = 1); one reaching step (3) again, or finding the root unavailable, leaves it. |
| F3 | ING-019: the re-probe holds only while no source has ever been recorded under the root; once one has, the record is final even if every source is later removed (a `removed` source still counts). |
| F4 | ING-019 step (1): the swapped-name check applies to the probed entry only ("no other entry of the listing is checked"). Step (2) compares by file identity alone and does not check the parent's listing, since a folder has no second hard link on the supported file systems, so a separate entry there is never the same file. This matches the code being built (`ingest/roots.py`). |
| F5 | ING-019's test adds: an empty root on another device records `assumed`; after a lettered file is added on a case-sensitive file system the next `sync` records `exact`, `probed` = 1, before its first source; after a source exists no further probe, also after every source is removed; a hard link at the probed entry's swapped name gives `exact`. ING-012's test adds: hard link plus followed symbolic link to one file give one source at the first sorted path whatever the walk's order, nothing counted or warned; `a-b/x` against `a/b` gives `a-b/x`. |
| F6 | ING-012: paths compare in `/`-joined form as whole strings by code point (as `roots._raw_rel` does); the other paths are not counted and give no warning; when a later sync finds another first path, the source at the old path is `removed` and the file `added` at the new one, paired by ING-040 as a move. |
| F7 | Section 11 step 6: "In the built-in splitter, `。`, `！` and `？` end a sentence in every text, whatever its language." |
| F9 | Step 6: `pysbd` runs with language `en` for every document. Extras row "Better sentences": now "a fuller abbreviation and number rule set for the sentence splitter of section 11, step 6, run with language `en` for every document". |
| F10 | Step 6 reordered: the split chain (sentences, whitespace, characters; pieces packed to the target) comes first, then the splitter choice, then the absent-extra fallback with ING-132's notice. |
| F14 | ING-172: "`ingest.language.detect` switches detection off." |
| F15 | No spec change. ING-207 already says an algorithm change raises the number; no `chunker_version` has been issued yet (Task 24, which writes it, is not built), so step 7's change raises nothing. The plan's Task 24 may note that the first issued version already includes step 7 as written. |

## Checks

| Command | Exit | Result |
|---|---|---|
| `uv run python tools/spec_check.py` | 0 | 1894 IDs defined, no problem |
| `uv run python tools/doc_check.py decisions` | 0 | |
| `uv run python tools/doc_check.py open-items` | 0 | |
| `uv run pytest -q --suite docs --suite config --suite pipeline` | 1 | 6 failed, 1809 passed, 1 skipped |

Two failures come from this edit: `tests/docs/test_roadmap_rules.py` RDM-203 (both tests) report
that ING-204 is missing from the M1 phase map (`docs/plans/2026-11-29-m1-phases.md`, row `P2 ING
040 350`, count 90 now 91) and from the P2 plan's requirement map
(`docs/plans/2026-12-10-m1-p2-ingestion.md`). Those files need ING-204 added. The four failures in
`tests/config/test_keys_ingest.py` (named `__CFG_102` and `__CFG_103`) are in a test file being
changed in the working tree by other work and not committed; once the edit lands they should be
named for ING-204.
