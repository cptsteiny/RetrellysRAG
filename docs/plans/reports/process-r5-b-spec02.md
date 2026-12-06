# Process audit R5, group b: spec 02 in-place clean-up

The coordinator saved this report from the agent's final message. The `spec-writer` agent
has no shell and may write only its one spec file, so it ran no checks; the coordinator runs
them for the whole of wave 2.

## Section 19.1 refiled by topic (IDs unchanged)

| Requirement | New place |
|---|---|
| STO-344 (relative data-home path) | Section 2, after STO-011 |
| STO-341 (reopen after a crash on Windows) | Section 4, after STO-061 |
| STO-345 (changes through triggers and cascades) | Section 11, after STO-154 |
| STO-347 (busy cap) | Section 12 jobs table, after STO-166 |
| STO-342, STO-343 | Section 12 lease table, after STO-196 and STO-198 |
| STO-346 (query-log open during a migration) | Section 15, after STO-271 |

Section 21's M1 row reads "STO-341 to STO-347 (sections 2, 4, 11, 12 and 15)"; range kept.
Header: Last changed `2026-12-05 (CH-005)`; D-022 and D-024 added to "Implements decisions".

## Open points removed

| # | Question | Answer now in |
|---|---|---|
| 1 | Contentless FTS5 on the bundled SQLite | Section 6, "Why the two tables differ"; STO-094 |
| 2 | Orphaned vectors | STO-103 (spec 01 DAT-147) |
| 3 | `parse_status` value `no_text` | Section 5 `source_versions` row |
| 4 | Corpus configuration layer | Section 5 `corpus_settings` row; STO-151 |
| 5 | Vector normalization | STO-100 |
| 6, settled parts | Mixed counter reads; lock behaviours | STO-111; STO-193 |
| 7 | Cache tables | Section 5 conventions and rows; STO-300 |
| 9 | Plugin data directory | STO-019 |
| 10 (b) | A `\\?\` path opens on Windows | STO-014 |
| 10 (c), crash part | Disk I/O error on the first open after a kill | STO-341 |
| 10 (d) | Lock behaviours on all three systems | STO-193 |
| 10 (e) | `F_FULLFSYNC` and directory sync | STO-140, STO-113, section 4 `checkpoint_fullfsync` |
| 11 | One worker per corpus | STO-163 (D-050) |
| 12 | No holder after a takeover from a stalled process | STO-342 |
| 14 | File writes by a holder that loses the lease | STO-343, STO-111, STO-143 |
| 16 | Matching text in specs 11 and 12 for STO-344 | CFG-053, CFG-056, PLG-051 |
| 17 | A reader of an older database | STO-253 and section 14 read path |
| 18 | `trigram_search` while a rebuild is pending | STO-094, section 6 |
| 20 | Busy job forever | STO-347, section 12 Busy jobs (D-110) |

Still open, numbers unchanged: 6 (a), (b); 8; 10 (a), (c) (virus scanners); 13; 15; 19; 21.

## Carried text (the only substantive additions)

- Section 5 conventions: the cache tables `result_cache` and `llm_cache` (with `llm_cache_inputs`) follow the rule of `pair_verdicts` (STO-076): any entry may be deleted at any time and nothing depends on one (from point 7).
- Section 6: spec 04 names the retrieval path that calls `trigram_search`; until it does, `chunk_trgm` is built and kept current and nothing queries it (from point 18).
- Section 6: the M1 keyword tests check these behaviours on all three systems (from point 1).
- STO-100: a model whose publisher intends un-normalized dot-product ranking is ranked by cosine (from point 5).
- STO-111: the protocol must exclude a mixed read, not only tolerate it (from point 6).
- STO-342: the situation after a step-5 takeover from a stalled holder (from point 12).
- STO-343: file writes are check-then-act, so the purge and vector-file writes are fenced (from point 14).

## Citations elsewhere (for the coordinator)

| Place | Cites | Should cite |
|---|---|---|
| src/retrellysrag/storage/durable.py:4 | op 10 (e) | STO-140, STO-113 |
| tests/platform/test_durable.py:1 | op 10 (c), (e) | STO-140; op 10 (c) only for virus scanners |
| tests/storage/test_reopen_after_crash.py:822 | op 10 (c) | STO-341 |
| tests/platform/test_counter_probe.py:3 | op 6 | STO-111 |
| tests/support/counter_proc.py:1 | op 6 | STO-111 |
| docs/specs/05-query-pipeline.md:488 | op 7 | spec 02 section 5, STO-300 |
| docs/specs/07-corpora-and-subscriptions.md:113, :571 | op 4 | STO-151 |
| docs/specs/11-plugin-and-cli.md:479 | op 9 | STO-019 |
| docs/specs/12-configuration.md:726 | op 4 | STO-151 |
| docs/specs/16-roadmap.md:65, :91 | ops 1, 6 | section 6; STO-111, STO-193 |
| docs/plans/2026-11-29-m1-phases.md:78 | section 19.1 | sections 2, 4, 11, 12, 15 |
| docs/plans/m0-lessons.md:18 | section 19.1 | STO-344 to STO-346 |
| docs/prompts/kickoff-m1-tier1-end-to-end.md:314 | op 18 | STO-094 |

Still live, no change: tests/storage/test_vecfile.py:468 (6 a); tests/storage/test_paths.py:4, :286 (10 a); src/retrellysrag/storage/usage.py:257 and tests/storage/test_usage.py:292 (8). Finished plans (P1 plan, M0 plan) and records keep their citations.

## Other notes

- The heading of section 16 has no blank line before it.

## Proposed CH row

| CH-005 | 2026-12-05 | `docs/specs/02-storage.md` | In-place clean-up: section 19.1 refiled by topic (STO-341 to section 4, STO-344 to section 2, STO-345 to section 11, STO-342, STO-343, STO-347 to section 12, STO-346 to section 15; IDs and section 21 ranges unchanged); settled open points 1 to 5, 7, 9, 11, 12, 14, 16 to 18, 20 and the settled parts of 6 and 10 removed with their answers in the body; inline review and date histories cut to tags; header adds D-022, D-024 | owner, 2026-12-05; process audit R5 |
