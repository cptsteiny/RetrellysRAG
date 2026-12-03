# Review R3: Records and corpus layer (M1 P1, Tasks 13, 14, 15, 6)

| | |
|---|---|
| Plan | `docs/plans/2026-11-29-m1-p1-storage-core.md`, Tasks 13 (a3269c2), 14 (366823f), 15 (db9c92c), 6 (31eccb1) |
| Reviewer | `code-reviewer`, 2026-12-01 |
| Method | Read the specs (01 sections 2 to 4, 8, 9; 02 STO-053, STO-108, STO-151, STO-283; 12 sections 2, 4, 11), D-062, D-070, D-101, D-103, D-105, D-109, the plan tasks, the four reports, the R1 audit, and all of the code and tests. Probes and 29 single-fault changes ran in a scratch worktree at 31eccb1 (removed afterwards); nothing in the shared tree was changed |
| Result | 0 must-fix, 3 should-fix, 4 notes |

Classes: **must-fix** (wrong behaviour now, data loss, safety, a broken decision),
**should-fix** (a real defect or gap that a later task will hit), **note** (low impact, or a
spec or plan point for the coordinator).

## R3-F1 `set_status` turns a tombstoned artifact into a `stale` one with no text, which `returnable(flag)` then returns

| Field | Content |
|---|---|
| ID | R3-F1 |
| Class | should-fix (tell Task 20) |
| Status | confirmed (probe P1) |
| Requirement | DAT-164 ("Tombstoned artifacts are never returned"); spec 01 section 8.1 (`text` is null after tombstoning); DAT-165 (the way back from a non-valid state is a regeneration that rewrites `text`); spec 01 section 9 steps 5 to 7 |
| Where | `src/retrellysrag/storage/artifacts.py:191-213` (`set_status`: only the `valid` branch checks for a null `text`); `:258-288` (`dependents` returns tombstoned artifacts too) |
| Scenario | Artifact A loses its last support and is tombstoned (text erased). Later a propagation reaches A again: through `dependents` (which lists every status) for a lost `context` input, or through the step 7 closure. Step 6 read literally sets `stale` when some support is live, for example after a reverted file makes the support chunk live again. `set_status(A, "stale")` succeeds. A is now `stale` with `text = NULL`, and `returnable([A], stale_derived="flag")` returns `{A: "stale"}`, so a query with `query.stale_derived = flag` gets an evidence item for an artifact that was erased, with no text. Also: a second `set_status(..., "tombstoned")` overwrites the first tombstone's `invalidated_at` and `invalid_reason` |
| Evidence | Probe P1: after `set_status(aid, "tombstoned")` then `set_status(aid, "stale")`, `get` gives status `stale`, text `None`; `returnable(flag)` gives `{aid: 'stale'}`; `dependents([("chunk", c)])` lists the tombstoned `aid`. The implementer's deviation 3 guards exactly this invariant ("text is null only when tombstoned") for `valid` only |
| Suggested fix | Make `tombstoned` terminal in `set_status` except through `rewrite`: refuse (`ValueError`) or ignore any `set_status` of a row whose `text` is null, and test both. Tell Task 20 to skip tombstoned artifacts when it applies step 6 |

## R3-F2 The write-time cross-key check uses the registry defaults, so `CorpusSettings.set` refuses valid writes and accepts invalid ones

| Field | Content |
|---|---|
| ID | R3-F2 |
| Class | should-fix (an interface gap; latent in P1, hit when P3 or P6 writes corpus keys under an owner's rule) |
| Status | confirmed (probe P2) |
| Requirement | CFG-103 ("evaluated on the effective values the write would produce ... A write that would break it is refused"); CFG-120 ("Every writer validates a write before it applies it, so an invalid value is never written"); CFG-100 ("One code path validates every layer and every writer") |
| Where | `src/retrellysrag/config/corpus_layer.py:247-282` (`check_corpus_write` calls `reg.validate(canonical, decoded, "corpus")` with no view, so `registry.py:385-392` uses `_DefaultsView`); `src/retrellysrag/storage/settings.py:105-110` (`set` has no way to pass one) |
| Scenario | With the test pair rule `low <= high` (defaults 1 and 10): (a) the user layer sets `high = 100`; a corpus write of `low = 50` is valid in the effective configuration, but `check_corpus_write` refuses it with `CFG_VALUE_INVALID` (50 > default 10). A P6 `corpus_configure` that checks against its snapshot first still cannot write it, because `set` re-checks against the defaults. (b) The user layer sets `high = 3`; a corpus write of `low = 5` passes (5 <= 10) and is stored, and every later load ignores it as `invalid_value`: an invalid value was written. Real pairs: `ingest.chunk.overlap_tokens` against `target_tokens` (CFG-103's own example) once P3 registers them with the corpus layer |
| Evidence | Probe P2: (a) `check_corpus_write("t6.pair.low", "50")` raised `CFG_VALUE_INVALID` while `snap.with_corpus(layer).get("t6.pair.low") == 50`; (b) `check_corpus_write("t6.pair.low", "5")` returned `("t6.pair.low", "5")` and `with_corpus` then ignored it (`IgnoredKey('t6.pair.low', 'corpus', 'invalid_value')`). The implementer raised it as open point 6 |
| Suggested fix | Add `view: EffectiveView | None = None` to `check_corpus_write` and `CorpusSettings.set` and pass it to `reg.validate`; a caller with a snapshot passes `snap.with_corpus(current_layer)` overlaid with the new value. Keep the defaults only for a caller with no snapshot, and say so in the docstring. Record the signature change before Tasks 19 and 20 start |

## R3-F3 A held restrictive key of a non-`bool` type loosens to the kept user value when the corpus layer is stricter

| Field | Content |
|---|---|
| ID | R3-F3 |
| Class | should-fix (latent: no P1 key is restrictive and allows the corpus layer; the full rule is P3's, phase map "From P1") |
| Status | confirmed (probe P3) |
| Requirement | D-105 ("a held key therefore never loosens while another key changes"); D-062, D-070 (fail closed); CFG-116 ("A held key takes the stricter of its held value and any valid value another layer gives"); CFG-118 last sentence (the stricter of the kept value and any valid value another layer gives) |
| Where | `src/retrellysrag/config/resolver.py:175-176` and `:221-235` (`_stricter`: for a type other than `bool`, unequal values return `lower`, the kept value) |
| Scenario | A restrictive enum key with held value `never` allows the corpus layer (as `ingest.secrets.*` will in P3). User layer `always`, corpus row `never`: the effective value is `never` (the corpus layer wins). The user's `config.toml` then stops parsing, or gets an invalid value for this key, in a running process: the key is held, its kept value is `always`, and `with_corpus` now returns `always`. Breaking the user file loosened the corpus's setting |
| Evidence | Probe P3: `good.with_corpus(corpus).get("t6r.policy") == "never"`; after an unparseable file (`kept=good`) and, separately, after an invalid user value, `with_corpus(corpus).get("t6r.policy") == "always"`. The report's deviation 7 calls this "fails closed to the M0 behaviour", but M0 had no corpus layer; the fallback that fails closed without an order is the held value (by CFG-116 the strictest value of the key) |
| Suggested fix | In `_stricter`, when the type has no order and the two values differ, return the key's held value (source `default`), not `lower`; P3's `stricter` replaces it. Add the probe as a test with a test-only restrictive enum key |

## R3-F4 `line_count` has no spec definition, and the repository rejects the other common convention

| Field | Content |
|---|---|
| ID | R3-F4 |
| Class | note (spec point; settle before P2's producer writes texts) |
| Status | confirmed (reading) |
| Requirement | Spec 01 section 2.2 (`line_count`, no definition); DAT-101 (`\n` the only break; lines 1-based, inclusive); DAT-126 (line numbers are the source file's) |
| Where | `src/retrellysrag/storage/chunks.py:75-80` (`line_count_of`: 0 for the empty text; a final `\n` opens no line), `:119-120` (`ValueError` on a mismatch) |
| Scenario | P2's assembler counts lines as `text.count("\n") + 1` (what M0's own fixture in `tests/storage/test_schema.py:243` writes). Every text file ending with `\n`, which is most of them, then fails `put_text` with `ValueError`, and the document commit fails. Task 14's convention is the defensible one (the count is the highest line a placement can name), but it exists only in code |
| Evidence | Spec 01 defines no count; the two conventions differ for the empty text and for a text ending with `\n` |
| Suggested fix | Add one sentence to spec 01 section 2.2 (`line_count`: the number of lines of DAT-101; 0 for the empty text; a final `\n` ends a line and opens none), and tell P2 to use `line_count_of` |

## R3-F5 An `index.lexical` change through `tiers.tier`'s derived default does not discard a keyword rebuild

| Field | Content |
|---|---|
| ID | R3-F5 |
| Class | note (latent: P1 registers neither key; settle before P3 registers `tiers.tier` and the switches) |
| Status | unverified (depends on how P3 and spec 06 write a tier change) |
| Requirement | STO-283 ("Discarding a rebuild": the transaction that writes a new `index.lexical` value; the swap follows `options.lexical`); CFG-014 (`tiers.switches."<switch>"` defaults from the preset of the corpus's `tiers.tier`); TIR-028 (a corpus leaving T0 turns `index.lexical` on; one rebuild job at a time); STO-053 |
| Where | `src/retrellysrag/storage/settings.py:98-103` (the discard runs only when the stored row of `tiers.switches."index.lexical"` changes) |
| Scenario | A corpus at T0 (`index.lexical` off by preset) has a `rebuild_keyword_index` running with `options.lexical = false`, so its units write no rows. A `corpus_settings` write of `tiers.tier = "t1"` (ESC-021) turns `index.lexical` on through the derived default, with no switch row written: no discard happens, and TIR-028's enqueue adds no job because one is running. The rebuild swaps in an empty `chunk_fts`, and lexical search at T1 returns nothing until another rebuild |
| Evidence | Reading: `_after_change` compares only the stored JSON of the switch key; spec 04 says the switch's default comes from the tier preset |
| Suggested fix | Decide in P3 (or in a spec 02 wording point) whether "a new `index.lexical` value" means the effective value; if so, compare the corpus's effective `index.lexical` before and after any corpus-layer write that can change it (the switch row or `tiers.tier`) and discard when it differs |

## R3-F6 `check_corpus_write` returns `COR_KEY_FIXED` before the registry check; CFG-251 puts it after

| Field | Content |
|---|---|
| ID | R3-F6 |
| Class | note (spec wording point for the end-of-phase clarification) |
| Status | confirmed (reading) |
| Requirement | CFG-122 (`COR_KEY_FIXED` "from every writer"); CFG-251 (order: registry known, writable, then not fixed); CFG-100 (one code path for every writer) |
| Where | `src/retrellysrag/config/corpus_layer.py:263-270` |
| Scenario | `corpus_uid` is not a registry key. `CorpusSettings.set("corpus_uid", ...)` returns `COR_KEY_FIXED`; a P6 `config` tool that follows CFG-251 step 2 returns `CFG_KEY_UNKNOWN` for the same write. For `ingest.chunk.tokenizer` (class F) CFG-251 step 3 may answer `CFG_KEY_NOT_WRITABLE` with reason `class` before step 4. Two writers, two codes |
| Evidence | The implementer's deviation 4 follows CFG-122 and the plan's test; the specs disagree with each other |
| Suggested fix | Reword CFG-251 to place the fixed-key check first (or say CFG-122 overrides its order), so P6 reuses `check_corpus_write` rather than a second order |

## R3-F7 The `reprocess` context also allows `source_mtime_ns`, which the plan's test says only `touch` allows

| Field | Content |
|---|---|
| ID | R3-F7 |
| Class | note (minor) |
| Status | confirmed (reading) |
| Requirement | DAT-071 (`source_mtime_ns` changes "for a file touched without a content change"); plan Task 13 test text ("`source_mtime_ns` updates only in context `touch`") |
| Where | `src/retrellysrag/storage/documents.py:97`; `tests/storage/test_documents.py:319` asserts the opposite of the plan's sentence |
| Scenario | A reprocess from the stored original (MST-126), which reads no file, can rewrite `source_mtime_ns`; the next sync's cheap check (section 11) then compares against an mtime the reprocess wrote rather than one read from the file. Low impact: the caller has to pass the field |
| Evidence | `_CONTEXTS["reprocess"] = VERSION_ALWAYS | VERSION_TOUCH | VERSION_REPROCESS`; the plan's rule reads "`reprocess`: plus `VERSION_REPROCESS`" |
| Suggested fix | Drop `VERSION_TOUCH` from `reprocess` and change the test, or record that the plan meant the sets to accumulate; either is fine once written down |

## Judgement of the reported deviations

| Task | Deviation | Verdict |
|---|---|---|
| 13 | Updates of a missing row raise `ValueError`; findings checked before the delete; `date_candidates` in insertion order; null `tags` and `detail` read as empty | Sound. The null-to-empty mapping only matters for rows written outside the repository |
| 14 | `line_count` convention | Sound choice, but a spec gap: R3-F4 |
| 14 | Extra checks (one version per call, `char_end` inside the text, region owner) | Sound; each refuses before any write |
| 15 | `artifact_seq` from the record ignored | Sound (STO-108) |
| 15 | `rewrite` clears `invalidated_at` and `invalid_reason` | Sound; not fixed columns, and consistent with `valid` |
| 15 | `set_status("valid")` refused on a null `text` | Sound, but the same guard is missing for `stale`: R3-F1 |
| 15 | Upsert on the `corpus_meta` high row | Sound; R1-F4 concerns only triggered tables |
| 6 | Write-time cross-key check against registry defaults (open point 6) | Not sound as a final interface: R3-F2 |
| 6 | Fixed key checked before unknown, against CFG-251 | Follows CFG-122; spec wording point R3-F6 |
| 6 | Non-`bool` stricter rule keeps the user's held resolution | Loosens: R3-F3 |
| 6 | A `wrong_layer` row of a restrictive key holds it | Fails closed, consistent with M0's user layer; untested (removing it passes every test) but not required by the plan |
| 6 | Epoch raised on an unchanged flagged `set`; the discard only on a change | Matches CFG-038 and STO-283 |
| 6 | CFG-123 not applied | Placed in P3 by the phase map (waits for P2's scan) |

## Checked and found sound

- **R1 audit items.** No `INSERT OR REPLACE`, `REPLACE INTO` or upsert touches `derived_artifacts`, `origin_records` or `ledger_events`; every `UPDATE` of `derived_artifacts` leaves the trigger's fixed columns out (`set_status`, `rewrite`). The upserts that remain are on `extracted_texts`, `corpus_meta` and `corpus_settings`, which carry no trigger. No record is hashed, put in a set or used as a key (R1-F9).
- **Transactions.** No module under review issues `BEGIN`, `COMMIT`, `ROLLBACK` or `SAVEPOINT`, opens a store transaction, or raises the epoch, except `CorpusSettings`, which raises it inside the caller's transaction as CFG-038 says. `WriteTxn.query` is guarded like `execute`, so `upsert_chunk`'s `INSERT ... RETURNING` still counts as a visible change. The keyword-rebuild discard's `DROP TABLE` statements roll back with the transaction (tested).
- **D-109 and D-101.** `input_fingerprint` is the full SHA-256 of `canonical_json(["input_fingerprint", sorted pairs, generator_fingerprint])`: compact, non-ASCII kept, one pair per link with duplicates, sorted by code point on `input_id` then `input_hash`. `artifact_id` uses the distinct sorted input ids and writes `null` for a missing item key (D-103).
- **Spec 01 invariants.** DAT-010 (code-point span check before any write), DAT-011 (`unplaced` and the `delete_chunks` guard on retained versions), DAT-012 (`live` on `current`, `indexed` on `searchable`), DAT-071 field sets (apart from R3-F7), DAT-140 to DAT-146 (refusals, links without a cap, transitive cycle-safe dependents, recompute without a model, fixed id), STO-108 (seq from the stored high, written in the same transaction).
- **CFG-006.** `CorpusSettings.rows` reads inside the caller's read transaction; the test shows a commit from another store invisible until the next transaction.
- **STO-053.** The discard runs in the settings write's own transaction, with no lease consulted (the test installs a verifier that fails if called), only on a changed stored value or a removed row, and rolls back with it.
- **Test strength.** Each of 29 single-fault changes (indexed as live, superseded as non-retaining, no span check, deduplicated or reordered fingerprint pairs, roles in the fingerprint, non-transitive dependents, seq reuse, tombstone keeping text, tombstoned input counted, grounding in any version, tombstoned returned, context prefix of any status, missing id or fingerprint check, `content_sha256` mutable, no `corpus_uid` check, no `line_count` or sha check, unset without epoch, lost counting superseded as live, unguarded `delete_chunks`, regions not deleted first, high not written, `valid` keeping the invalidation, stricter rule removed, barred check removed) made at least one test fail. Only the `wrong_layer` hold of deviation 9 is untested.
- **Logging and privacy.** Ignored-key log lines and notices carry key, layer, reason and corpus id, never a value; error messages of the repositories name ids and fields, never document text.

## Audit (coordinator, 2026-12-01)

| Finding | Outcome |
|---|---|
| R3-F1 | Confirmed. Fix now in fix batch FB-2: only `rewrite` changes a tombstoned artifact; a second tombstone keeps the first's time and reason. Task 20's dispatch also says step 6 skips tombstoned artifacts |
| R3-F2 | Confirmed. Fix now in FB-2: an optional effective-values keyword argument on `check_corpus_write` and `CorpusSettings.set` (a keyword with a default, allowed by the plan's Interfaces rule); P6's tools pass their snapshot |
| R3-F3 | Confirmed (latent). Fix now in FB-2: a non-bool held restrictive key keeps the held value when the two differ, until P3 adds the per-key order |
| R3-F4 | Agreed. Spec 01 gets a `line_count` sentence (Task 14's convention) in the end-of-phase spec clarification |
| R3-F5 | Unverified; belongs to P3 (tier and switch keys). Placed in the kickoff for P3's planning: a derived change of `index.lexical` must also discard a keyword rebuild |
| R3-F6 | Agreed. CFG-122 and CFG-251 wording in the end-of-phase spec clarification |
| R3-F7 | Confirmed against DAT-071 ("For a file touched without a content change: `source_mtime_ns`"). Fix now in FB-2 |

## Re-review of FB-2 (commit fffed32, 2026-12-02)

Reviewer: `code-reviewer`. Method: the fix diff and report `docs/plans/reports/m1-p1-fb-2.md` read against DAT-071, DAT-164, DAT-165, CFG-103, CFG-116, CFG-118, CFG-120 and D-105. Red run repeated: the three test files of fffed32 copied into a scratch worktree at `fffed32^` and run with that worktree's `src`: `4 failed, 55 passed`, exactly the four new or changed tests. Mutations of the fixed code in a second scratch worktree, each caught by the new tests: `check_corpus_write` passing `view=None`; `CorpusSettings.set` dropping `effective`; `_stricter` returning the kept value, or the corpus value, where it now returns the held value; a second tombstone overwriting the first. Probes ran under `tests/_review_fb/` (deleted). Worktrees removed.

| Finding | Verdict |
|---|---|
| R3-F1 | Resolved. `set_status` reads the row first (unknown id still `LookupError`), refuses `stale` and `valid` on a tombstoned row, and makes a second `tombstoned` a no-op. The test fails on the old code and under the overwrite mutation |
| R3-F2 | Resolved for `set`. `effective` reaches `KeyRegistry.validate(view=...)`, which overlays the written value (`_Overlay`), so the check runs on the values the write would produce (CFG-103). Both directions and the corpus's own rows are tested, and each of the two mutations is caught. The residual gap for `unset` is FB2-F1 below |
| R3-F3 | Resolved (fails closed). A held key of a type other than `bool` never loosens to the kept value. The point about how strict it is goes in FB2-F3 |
| R3-F7 | Resolved. `reprocess` no longer allows `source_mtime_ns`. The changed test fails on the old code |

### FB2-F1 `unset` of a corpus row is not checked against CFG-103, so it leaves a stored row every load ignores

| Field | Content |
|---|---|
| Class | should-fix (latent until P6's `corpus_configure` and `config unset` write corpus rows; the same requirement as R3-F2) |
| Status | confirmed (probe) |
| Requirement | CFG-120 ("Every writer validates a write before it applies it, so an invalid value is never written"); CFG-103 (a write that would break a cross-key rule is refused); CFG-013 (`unset` returns the key to the layer below) |
| Where | `src/retrellysrag/storage/settings.py:133-144` (`unset` checks only fixed and assignment keys, and takes no `effective`) |
| Scenario | Corpus rows `t6.pair.high = 100` and `t6.pair.low = 60` (no user value). `unset(t6.pair.high)` succeeds, so the effective `high` drops to the default 10. The stored `low = 60` now breaks the rule: each load ignores it (`CFG_KEY_IGNORED`, `invalid_value`) and `low` silently becomes the default 1. The real pair is `ingest.chunk.overlap_tokens` against `target_tokens` once P3 registers them with the corpus layer |
| Evidence | Probe: `unset` returned `True`, leaving the rows `[('t6.pair.low', '60')]`. After that, `with_corpus` gives `low = 1` from source `default`, with `IgnoredKey('t6.pair.low', 'corpus', 'invalid_value')` |
| Suggested fix | Give `unset` the same `effective` keyword. Check every rule of the unset key on the view with that key's value replaced by the value of the layer below, and refuse with `CFG_VALUE_INVALID` as `set` does. Add the probe as a test |

### FB2-F2 An empty `Mapping` passed as `effective` silently becomes the defaults

| Field | Content |
|---|---|
| Class | note |
| Status | confirmed (probe) |
| Requirement | CFG-103; report deviation 2 ("so does a plain `Mapping`") |
| Where | `src/retrellysrag/config/registry.py:385`, `:391` (`view or _DefaultsView(self)`) |
| Scenario | A caller passes `effective={}`. The view is falsy, so the defaults stand in. A `Mapping` that leaves out the paired key yields `None` for it, and the rule passes |
| Evidence | Probe: `effective={}` refused `low = 50` against the default `high = 10`. `effective={"x": 1}` accepted it. A `ConfigSnapshot` defines no `__len__` or `__bool__`, so a snapshot is never affected |
| Suggested fix | Use `view if view is not None else _DefaultsView(self)`. Type the docstring as "a snapshot", not "any Mapping" |

### FB2-F3 With no order, the fallback can be stricter than either layer

| Field | Content |
|---|---|
| Class | note (for P3's per-key order) |
| Status | confirmed (reading; the test asserts it) |
| Requirement | CFG-118 ("the stricter of the kept value and any valid value another layer gives applies"); D-062 and D-070 (fail closed) |
| Where | `src/retrellysrag/config/resolver.py:221-239` |
| Scenario | A held enum key with held value `never`, kept `always` and a corpus value of `ask` resolves to `never`, a value neither layer gives. For SEC-178's ordering this blocks cloud use that `ask` would allow, while the user file is broken in a running process |
| Evidence | `_stricter` returns `spec.held_value` with source `default` when both values differ from it. `test_held_unordered_key_never_loosens_to_kept_value__CFG_116__CFG_118__D_105` asserts `ask` gives `never` |
| Suggested fix | None in P1: it fails closed and never loosens (D-105). P3's per-key order must replace it. That replacement should be listed in P3's phase map, so the extra strictness does not ship |

Sound: `set_status`'s refusal is a `ValueError` naming `rewrite`, an input error that is never retried. No refusal carries document text. The new keyword arguments keep the positional signatures (plan, Interfaces).

## Audit of the FB-2 re-review (coordinator, 2026-12-02)

| Finding | Outcome |
|---|---|
| R3-F1, F2, F3, F7 | Closed; the re-review repeated the red runs and caught every mutation |
| FB2-F1 `unset` not checked against CFG-103 | Confirmed (probe). Fix now: batch FB-7, before Task 19 |
| FB2-F2 an empty `Mapping` reads as no view | Accepted as is: callers pass a snapshot, never an empty mapping |
| FB2-F3 fallback for a held key with no order | Placed in P3: the per-key order replaces the fallback; it fails closed today (D-105) |
