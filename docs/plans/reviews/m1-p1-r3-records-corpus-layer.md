# Review R3: Records and corpus layer (M1 P1, Tasks 13, 14, 15, 6)

| | |
|---|---|
| Plan | `docs/plans/2026-11-29-m1-p1-storage-core.md`, Tasks 13 (e418bbf), 14 (401089a), 15 (0b5f053), 6 (ac22b36) |
| Reviewer | `code-reviewer`, 2026-12-01 |
| Method | Read the specs (01 sections 2 to 4, 8, 9; 02 STO-053, STO-108, STO-151, STO-283; 12 sections 2, 4, 11), D-062, D-070, D-101, D-103, D-105, D-109, the plan tasks, the four reports, the R1 audit, and all of the code and tests. Probes and 29 single-fault changes ran in a scratch worktree at ac22b36 (removed afterwards); nothing in the shared tree was changed |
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

## Re-review of FB-2 (commit 819d278, 2026-12-02)

Reviewer: `code-reviewer`. Method: the fix diff and report `docs/plans/reports/m1-p1-fb-2.md` read against DAT-071, DAT-164, DAT-165, CFG-103, CFG-116, CFG-118, CFG-120 and D-105. Red run repeated: the three test files of 819d278 copied into a scratch worktree at `819d278^` and run with that worktree's `src`: `4 failed, 55 passed`, exactly the four new or changed tests. Mutations of the fixed code in a second scratch worktree, each caught by the new tests: `check_corpus_write` passing `view=None`; `CorpusSettings.set` dropping `effective`; `_stricter` returning the kept value, or the corpus value, where it now returns the held value; a second tombstone overwriting the first. Probes ran under `tests/_review_fb/` (deleted). Worktrees removed.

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

## Re-review of FB-7 (commit 38c40f1, 2026-12-02)

Reviewer: `code-reviewer`. Scope: the FB2-F1 half of FB-7 (`CorpusSettings.unset`, `src/retrellysrag/storage/settings.py:135-175`; the three tests in `tests/config/test_corpus_layer.py`). Method: the fix diff and report `docs/plans/reports/m1-p1-fb-7.md` read against CFG-013, CFG-103, CFG-120. The test files of 38c40f1 copied into a scratch worktree at `38c40f1~1`: all three unset tests fail there (with `TypeError: unexpected keyword argument 'effective'`, so the red run shows the API gap, as the report says, not the behaviour). Mutations of the fixed code in a second scratch worktree at 38c40f1 (below). Probes ran under `tests/_review_fb7/` (deleted). Both worktrees removed; `wt-b3` belongs to another agent and was left alone.

| Finding | Verdict |
|---|---|
| FB2-F1 | Closed for the contract the report states: `unset` called with a `ConfigSnapshot` that already holds the corpus layer. The reviewer's scenario (rows `high = 100`, `low = 60`; unset `high`) is refused with `CFG_VALUE_INVALID` and writes no row and no epoch. The call as the original probe made it (no `effective`) still returns `True` and leaves the broken pair (FB7-R3-1) |

Mutations of the fixed code, run against the three unset tests: the check body replaced by `pass` (2 fail: refusal, user-layer fallback); `view=None` (2 fail); lower value taken from the registry default only (1 fails: user-layer fallback); the rule-free early return removed (2 fail). The "effective state does not change" skip removed: all 3 pass (FB7-R3-3).

### FB7-R3-1 `unset` fails open whenever `effective` is missing, lacks the corpus rows, or is not a `ConfigSnapshot`

| Field | Content |
|---|---|
| Class | should-fix (latent until P6's `corpus_configure` and `config unset` call it; the same requirement and class as FB2-F1) |
| Status | confirmed (probe) |
| Requirement | CFG-120 ("Every writer validates a write before it applies it, so an invalid value is never written"); CFG-103; CFG-013 |
| Where | `src/retrellysrag/storage/settings.py:171-175` (`_check_unset`) |
| Scenario | Corpus rows `t6.pair.high = 100`, `t6.pair.low = 60`. (a) `unset(txn, "t6.pair.high")` with no `effective`: returns `True`, leaves `[("t6.pair.low", "60")]`, and the next load ignores `low` (`invalid_value`; `low` becomes the default 1). This is the call the FB2-F1 probe made. (b) `effective=user_snapshot()` (a snapshot without the corpus layer, a natural thing to pass because `set` is given the user snapshot in the report's own tests): `True`, same result. (c) With a user layer `high = 3`, corpus `high = 200`, `low = 5`, and `effective` any view that is not a `ConfigSnapshot` (a thin wrapper, a dict-like object): the layer below is taken as the registry default 10, so the unset is allowed, and the corpus ends with `high = 3`, `low = 5` ignored |
| Evidence | Probes (a), (b) and (c) each printed `True` and the pair left broken; with the snapshot that holds the corpus layer the same unset is refused. The cause is that the check needs two things from the caller and has no way to tell when it lacks them: (1) a view that holds this corpus's rows, and (2) a `ConfigSnapshot` for the user layer. Without (1) `effective.get(key) == lower` is true for any key and the check returns early; without (2) the layer below is wrong. The report discloses (a) and (c) as deviations 1 and 2; (b) is not disclosed. Because `unset` already holds the transaction, it can read the other rows itself |
| Suggested fix | Make `unset` build the state after removal from the store: take the user-layer snapshot (`effective` must be a snapshot with no corpus layer, or be refused with `TypeError`), rebuild the corpus layer from the stored rows less this key (`corpus_layer(...)`, then `snapshot.with_corpus(...)`), and refuse when that load ignores any row the current load does not. That removes both the skip and the dependence on the caller's view. At minimum, refuse (`TypeError`) an `effective` that is not a `ConfigSnapshot` for a key with rules, and say in the contract that a snapshot without the corpus layer is wrong. Tell P6 at dispatch |

### FB7-R3-2 The layer below is checked as a `corpus` write, so a value the corpus layer may not hold blocks the removal

| Field | Content |
|---|---|
| Class | note (no registered key has `layer_values` yet; reachable once one does) |
| Status | confirmed (probe) |
| Requirement | CFG-013 (`unset` returns the key to the layer below); CFG-120 |
| Where | `src/retrellysrag/storage/settings.py:175` (`validate(canonical, lower, "corpus", ...)`) |
| Scenario | A ruled key whose `layer_values` limits the corpus layer to `(1, 2)`. User layer `a = 9`, corpus row `a = 2`. Removing the row would make the effective value 9, the user's own value. `unset` raises `CFG_VALUE_INVALID` ("one of: 1, 2 (layer corpus)"), so the row cannot be removed. The value `lower` is not a corpus write, so the corpus layer's value restriction and any layer-specific validator should not apply to it |
| Evidence | Probe with a test-only key `t7.a`: `P5 refused CFG_VALUE_INVALID`, the effective value before the unset was 2 |
| Suggested fix | Check only the cross-key rules of the key against the overlay (evaluate `spec.rules` on `_Overlay(view, segments, lower)`), not the layer, bounds or validator of a write. The fix of FB7-R3-1 (compare the loads before and after) has the same effect |

### FB7-R3-3 The "effective value unchanged" skip is untested, and redundant for any real snapshot

| Field | Content |
|---|---|
| Class | note |
| Status | confirmed (mutation) |
| Requirement | testing rule "a test must fail with its requirement broken" |
| Where | `src/retrellysrag/storage/settings.py:173-174`; `tests/config/test_corpus_layer.py` `test_unset_of_an_unchanged_effective_value_is_allowed__CFG_103__CFG_013` |
| Scenario | The test's docstring says it pins the skip, but with the two lines removed all three unset tests still pass: the ignored rows (`high = 5`, `low = 60`; effective 10 and 1) validate against the layer below anyway. A load always leaves the effective values satisfying the rules, so for a snapshot that holds the corpus layer an unchanged key validates as it is. The skip does nothing there, and for a view without the corpus rows it adds nothing either (FB7-R3-1 (b) passes with or without it) |
| Evidence | Mutation: skip replaced by `if False: return`: `3 passed`. Report deviation 3 calls the skip "my addition" |
| Suggested fix | Either drop the skip, or add a test in which it matters. If FB7-R3-1 is taken, the skip goes with it |

### FB7-R3-4 Removing an ignored row can switch a stale row on

| Field | Content |
|---|---|
| Class | note |
| Status | confirmed (probe) |
| Requirement | CFG-103, CFG-110 (ignored rows) |
| Where | `src/retrellysrag/storage/settings.py:173-174` |
| Scenario | Corpus rows `high = 5`, `low = 60` (both ignored at load); user layer `high = 100`. The effective `high` is 100, the same as the layer below, so the unset of `high` passes. The load afterwards no longer sees a broken pair, and the old `low = 60` row, never in force before, becomes the effective `low` (1 before, 60 after). The pair is valid, so no rule is broken, but one `unset` changed another key's effective value without a word |
| Evidence | Probe: `P4 before: high 100 low 1`; `after: high 100 low 60` |
| Suggested fix | None needed for correctness. The P6 writer's notice should list the keys whose effective value changed (spec 12's `config unset` output), which the load comparison of FB7-R3-1 gives for free |

### Checked and found sound (FB-7, unset)

- A row that is absent returns `False` before any check; the check runs before the `DELETE`; a refusal writes nothing and raises no epoch (tested, and read in the code: `_after_change` runs after the delete).
- The `DELETE` and the epoch stay in the caller's transaction; `_stored` returns the text of the row, so a stored `null` is still a row.
- An unknown key, a key with no `corpus` layer and a key with no rules can always be removed, so stale rows of retired keys are cleaned up.
- `ConfigSnapshot.with_corpus(EMPTY)` gives the user layer or the default; it does not mutate the snapshot passed in.
- Both keys of the test pair carry the rule, so removing either key is checked.

### Audit outcome (to be filled by the coordinator)

| Finding | Outcome |
|---|---|
| FB7-R3-1 | Confirmed. Deferred to the end of P1 (fix batch FB-8): `set` and `unset` rebuild the corpus layer from the stored rows inside the transaction, so no caller-supplied view is needed for the cross-key check. No P1 task calls `unset` |
| FB7-R3-2 | Note. Applies when a key first registers `layer_values` (P3 keys); revisit then |
| FB7-R3-3 | FB-8: remove the skip or give it a test |
| FB7-R3-4 | Accepted: no broken pair results |

## Re-review of FB-13b (commit cc466f0, 2026-12-05)

Reviewer: `code-reviewer`. Scope: the whole of FB-13b (report `docs/plans/reports/m1-p1-fb-13b.md`): FB-8 (FB7-R3-1, FB7-R3-3), FB9-F1, the CFG-251 order, RF11-N1, R1-F6, the `STO_DB_READONLY` follow-up and the two CI flakes. Method: the diff read against STO-111, STO-113, STO-117, STO-163, STO-193, STO-253, STO-288, spec 02 section 14 (read path of an older corpus), CFG-013, CFG-103, CFG-120, CFG-251, CFG-354. Red runs repeated: the four changed test files copied into a scratch worktree at `cc466f0~1`, the new tests run there: `11 failed, 5 passed`, the same split the report gives (the five that pass are two CFG-251 values that already passed, the already-ignored unset test, and the two FB9-F1 cases, which guard against a mutant). Mutant of the slot test in a second scratch worktree. Probes ran under `tests/_review_fb13b/` (deleted). Both worktrees removed. At HEAD, `tests/config/test_corpus_layer.py`, `tests/storage/test_vecfile.py`, `tests/storage/test_db_readonly.py`, the STO-193 race and the STO-163 test: `110 passed` (macOS, 3.13).

| Finding | Verdict |
|---|---|
| FB7-R3-1 | Closed for `unset`: the layer is read from the stored rows in the write transaction (`BEGIN IMMEDIATE`, so no other writer between the read and the delete), whatever view is passed; a non-snapshot view is a `TypeError`. `set` still has a gap of the same kind (FB13b-F1) |
| FB7-R3-2 | Closed as a side effect: `unset` compares two loads and never validates the layer below as a corpus write |
| FB7-R3-3 | Closed: the skip is gone; the already-ignored test pins the "newly ignored" rule (the report's mutant) |
| FB9-F1 | Closed: the test passes on the code and fails on the D3 mutant (report) |
| CFG-251 order | Closed: the allowed-layers check is before the JSON parse, with the detail `validate` gives |
| RF11-N1 | Closed. `_append` syncs (the STO-140 full sync) after the row and id writes and before the first write at 160; a raising sync leaves `_write_counters` unreached and the `OSError` handler returns `(0, False)`, so the delta serves (`_delta` reads from the unchanged `high_water`). No other counter write in the append path precedes the sync. The rebuild path writes its header into its own `.tmp` file, syncs, then renames (unchanged, sound). The test fails on the old code |
| R1-F6, `STO_DB_READONLY` callers | Closed for the message; the migration change has a side effect on the read path (FB13b-F2) |
| STO-193 flake | Closed, with teeth: `lapse_s = 60` is written through `write_user` before the children start (the fixture's own `lapse_s = 3` is set the same way, so the override wins). The overlap and generation checks are unchanged, and the report's 0.05 s-lapse mutant fails them. Lapse takeovers keep their own tests |
| STO-163 flake | Release jitter handled, but the bound lost the test's teeth (FB13b-F3) |

### FB13b-F1 `set` accepts a row that a stored, already-ignored row then makes ignored

| Field | Content |
|---|---|
| Class | minor (latent until P6's writers call `set`; the same requirement as FB7-R3-1) |
| Status | confirmed (probe) |
| Requirement | CFG-120 ("Every writer validates a write before it applies it, so an invalid value is never written"); CFG-103 |
| Where | `src/retrellysrag/storage/settings.py:155-158` (`set` validates the key's rules on the loaded view only) |
| Scenario | Stored rows `t6.pair.high = 5`, `t6.pair.low = 30`: a broken pair, both ignored, so the effective values are the defaults 1 and 10. `set(t6.pair.low, 8)` is checked against the effective `high = 10` and accepted. The next load sees `low = 8`, `high = 5`, breaks the rule and ignores both: the row just written never applies, and each load logs `config key ignored` for it. The same holds for `set(t6.pair.high, 6)`. `unset` compares the load before and after; `set` does not |
| Evidence | Probe: after the write, rows `[('t6.pair.high', '5'), ('t6.pair.low', '8')]`, and `with_corpus` lists both `t6.pair.low` and `t6.pair.high` as ignored (`invalid_value`) |
| Suggested fix | After `check_corpus_write`, build the layer from the stored rows with the new row in place (`_layered`) and refuse with `CFG_VALUE_INVALID` when the written key, or any row the current load applies, is ignored by it, as `_check_unset` does. Add the probe as a test |

### FB13b-F2 A read-only refusal in a migration script now escapes the read path as `STO_DB_READONLY`, not `STO_SCHEMA_TOO_NEW`

| Field | Content |
|---|---|
| Class | must-fix (a regression of this batch; a stated code of spec 02 section 14 changes on the Windows path that rule was written for) |
| Status | confirmed (probe, real SQLite) |
| Requirement | Spec 02 section 14, `corpus.db` read path: "A file or directory that is not writable, or a read-only file system, gives `STO_SCHEMA_TOO_NEW` for every read of that corpus ... so does a migration that fails creating its backup copy or the database's journal for lack of permission while the source is unchanged (a read-only directory on Windows, which the writability test does not see)"; STO-253; STO-288 |
| Where | `src/retrellysrag/storage/migrate.py:751` (`_script_error` now returns `STO_DB_READONLY`); `src/retrellysrag/storage/corpus.py:273` (`_read_only_cause` treats a `RagError` as a permission cause only when its code is `STO_MIGRATION_FAILED`) |
| Scenario | An older corpus (version 1) whose `corpus.db` SQLite can open only read-only while `os.access` says it is writable: on Windows, a file or directory whose ACL denies writing (`os.access` there checks the read-only attribute only). The read open migrates; the backup copy succeeds; the script's first write fails with `SQLITE_READONLY`. Before FB-13b, `_script_error` gave `STO_MIGRATION_FAILED` chained to that error, `_read_only_cause` found it, and the read got `STO_SCHEMA_TOO_NEW` with one warning. Now `_script_error` gives `STO_DB_READONLY`, `_read_only_cause` returns `None` for any other code, and the read gets `STO_DB_READONLY` (logged at error) |
| Evidence | Probe on POSIX simulating the ACL case: `corpus.os.access` patched to return `True`, `corpus.db` made read-only with `read_only_file`, `SqliteCorpusStore.open(record, "read", cfg)`. At HEAD: `STO_DB_READONLY: The write to corpus.db of corpus older was refused as read-only and rolled back.` At `cc466f0~1`: `STO_SCHEMA_TOO_NEW`. The file and `user_version` are unchanged in both. A second probe that injects the read-only error into `_run_script` gives the same split. No existing test covers it: `test_older_corpus_read_refused_when_migration_impossible__STO_253` is caught by `os.access` before any script runs |
| Suggested fix | In `_read_only_cause`, accept a `RagError` with code `STO_DB_READONLY` as a permission cause (the version check that follows still guards it). Add the probe as a test under `tests/storage/test_m1_schema.py` |

### FB13b-F3 The STO-163 bound now passes a worker that breaks "starts within `election_poll_s`"

| Field | Content |
|---|---|
| Class | must-fix (the test of a requirement passes with the requirement broken; test only, no code change) |
| Status | confirmed (mutant) |
| Requirement | STO-163 ("kills the running process and checks the other job starts within `election_poll_s`"); testing rule "a test must fail with its requirement broken" |
| Where | `tests/storage/test_slots.py:289` (`<= 2.0 + 3.0`), `:274-284` (`last_held`) |
| Scenario | Mutant: the worker's tick set to `2 * election_poll_s` (4 s), so a freed slot is tried only every 4 s, twice the spec's bound. The new test passed 3 of 3 runs (`1 passed in 8.8s` each). The old test (`cc466f0~1`) failed 4 of 4 runs on the same mutant (`assert (987718.56 - 987714.45) <= (2.0 + 2.0)`, about 4.1 s). Counting from `free_at` removes the Windows release delay, so the extra second of margin is no longer needed for it; with it, the bound is 2.5 times the spec's 2 s. A second, smaller gap: when the worker takes the slot before this process first sees it free, every later `available()` call sees the slot held by the new holder and moves `last_held` forward, so the measured interval shrinks to one 50 ms poll whatever the delay between the worker's slot take and its `running` write |
| Evidence | Mutant runs above, in a scratch worktree at HEAD (removed) |
| Suggested fix | Tighten the bound counted from `free_at` to about `election_poll_s + 1.0` (the spec's 2 s plus a margin for the claim and the read; the expected delay is one 0.5 s tick), which the 4 s mutant fails; check it against a few POSIX runs before committing. The worker-first branch (the worker must win inside one 50 ms poll of the release) can stay as it is if its weakness is stated in the comment; counting it from `stop()` instead would bring back the Windows release delay |

### Checked and found sound (FB-13b)

- `set` and `unset` read rows and facts through the caller's `WriteTxn` (`BEGIN IMMEDIATE`): the check and the write see the same rows. A snapshot's own corpus layer is replaced (`with_corpus` starts from `_attach(None)`), so a stale view cannot pass a write.
- `unset`'s rule (refuse only rows newly ignored) is sound for rules over user and corpus keys: the user layer is checked against the defaults at load (`userfile.py:146`), so a rule whose only corpus key is the one removed cannot be broken by the removal.
- `log=False` is passed only by `CorpusSettings._layered`; the load paths (`engine/jobkinds.py:56`, `with_corpus` default) still log CFG-354's warnings. The fact-unreadable warning is still logged on a write's check (noise only).
- The `STO_DB_READONLY` messages name a file name or `directory <name>`, never a path; `_corpus_id_of` falls back to `None` on any SQLite error after the rollback.
- The vecfile test asserts the order spec 02 states (sync between the id write and the write at 160), the failure path for EIO and ENOSPC, exact search meanwhile, and that the lease-start checks then append. `_tombstone` writes no sync before its counters; spec 02 asks the sync of an append only.

### Audit outcome (to be filled by the coordinator)

| Finding | Outcome |
|---|---|
| FB13b-F1 | Fixed directly (coordinator, 2026-12-05): `set` compares the load with the new row against the load now, as `unset` does (`_check_layer_after`), and refuses `CFG_VALUE_INVALID` when the written row or a row applied now would be ignored. Test `test_set_refused_when_a_stored_ignored_row_would_make_it_ignored` (red first: DID NOT RAISE) |
| FB13b-F2 | Fixed directly: `_read_only_cause` accepts `STO_DB_READONLY` as a permission cause. Test `test_older_corpus_read_script_refused_read_only_is_too_new__STO_253` (the reviewer's probe; red first: `STO_DB_READONLY` != `STO_SCHEMA_TOO_NEW`) |
| FB13b-F3 | Fixed directly: bound from `free_at` tightened to `election_poll_s + 1.0`; the worker-first branch's weakness stated in the comment. The reviewer's mutant (tick `2 * election_poll_s`) fails 3 of 3; the test passes 5 of 5 on macOS. Windows unproven until CI resumes |

**FB-13b closed; R3 stays closed.**
