# M1 P1 Task 6: Corpus configuration layer

| | |
|---|---|
| Task | Task 6 of `docs/plans/2026-11-29-m1-p1-storage-core.md`, including STO-053's M1 part (an `index.lexical` settings write discards a keyword rebuild; STO-283, RR-7) |
| Agent | `implementer`, 2026-12-01 |
| Result | 18 new tests pass on Python 3.13 and 3.12; ruff check and format clean; nothing committed |

## Files

| File | Change |
|---|---|
| `src/retrellysrag/config/corpus_layer.py` | New. `FIXED_KEYS`, `META_KEYS`, `CORPUS_BARRED_PREFIXES`, `corpus_layer`, `check_corpus_write`, `affects_queries`, `corpus_notices`; helpers `is_fact_key`, `log_ignored`, and `CorpusLayer` (a `LoadedLayer` subclass carrying `corpus_id`). Imports nothing from `storage` |
| `src/retrellysrag/config/resolver.py` | `ConfigSnapshot.with_corpus(layer)`, the `corpus_layer` property, corpus resolution in `_resolve` (M0's body moved unchanged to `_resolve_lower`), `held` covers the corpus layer, `_stricter`, `_SafeView` |
| `src/retrellysrag/config/codes.py` | `COR_KEY_FIXED` (error, not retryable, the plan's hint and message) |
| `src/retrellysrag/storage/settings.py` | New. `CorpusSettings` (`rows`, `facts`, `set`, `unset`) and `LEXICAL_SWITCH_KEY`; the three keyword-rebuild discard statements inline |
| `tests/config/test_corpus_layer.py` | New. 18 tests (one parametrized over four barred prefixes) |

No other file was touched.

## Requirements covered by passing tests

| Requirement | Test |
|---|---|
| CFG-003 | `test_corpus_layer_applies_only_to_named_corpus__CFG_003`, `test_corpus_layer_read_in_query_snapshot__CFG_003__CFG_006` |
| CFG-006 | `test_corpus_layer_read_in_query_snapshot__CFG_003__CFG_006` |
| CFG-035 | `test_corpus_settings_rows_are_the_layer__CFG_035` |
| CFG-036 | `test_corpus_layer_holds_no_machine_or_security_data__CFG_036` (4 cases), `test_copy_keeps_every_corpus_settings_row__CFG_036` |
| CFG-037 | `test_fixed_and_meta_facts_read_only__CFG_037`, `test_facts_of_unregistered_keys_are_skipped__CFG_037` |
| CFG-038 | `test_settings_write_raises_epoch_for_affecting_keys__CFG_038`, `test_default_registry_history_keys__CFG_038`, `test_refused_writes_name_their_codes__CFG_038` |
| CFG-352 | `test_bad_corpus_rows_ignored_with_corpus_named__CFG_352`, `test_user_held_key_with_valid_corpus_value__CFG_352__CFG_118`, `test_corpus_layer_read_failure_fails_that_corpus_only__CFG_352`, `test_cross_key_rule_on_corpus_over_user__CFG_352` |
| CFG-118 (M1 clause: the kept value against another layer's valid value) | `test_user_held_key_with_valid_corpus_value__CFG_352__CFG_118` |
| STO-053 (M1 part) | `test_lexical_switch_write_discards_keyword_rebuild__STO_053` |

## Red run (step 1)

Run 1, the working tree before any code (`uv run pytest tests/config/test_corpus_layer.py -q`, exit 2):

```
tests/config/test_corpus_layer.py:21: in <module>
    from retrellysrag.config.corpus_layer import (
E   ModuleNotFoundError: No module named 'retrellysrag.config.corpus_layer'
ERROR tests/config/test_corpus_layer.py
1 error in 0.03s
```

Run 2, the M0 resolver: a scratch worktree at HEAD (`git worktree add --detach <scratch>/wt-head HEAD`)
with the new `corpus_layer.py`, `settings.py`, `codes.py` and the test copied in and HEAD's
`resolver.py` kept (`uv run --isolated pytest tests/config/test_corpus_layer.py -q`, exit 1):

```
E       AttributeError: 'ConfigSnapshot' object has no attribute 'with_corpus'   (7 times)
FAILED tests/config/test_corpus_layer.py::test_corpus_layer_applies_only_to_named_corpus__CFG_003
FAILED tests/config/test_corpus_layer.py::test_corpus_settings_rows_are_the_layer__CFG_035
FAILED tests/config/test_corpus_layer.py::test_fixed_and_meta_facts_read_only__CFG_037
FAILED tests/config/test_corpus_layer.py::test_bad_corpus_rows_ignored_with_corpus_named__CFG_352
FAILED tests/config/test_corpus_layer.py::test_user_held_key_with_valid_corpus_value__CFG_352__CFG_118
FAILED tests/config/test_corpus_layer.py::test_corpus_layer_read_failure_fails_that_corpus_only__CFG_352
FAILED tests/config/test_corpus_layer.py::test_cross_key_rule_on_corpus_over_user__CFG_352
7 failed, 11 passed in 1.09s
```

The 11 that passed in run 2 use only the two new modules, which run 1 shows absent before the
code.

**Mutation checks** (same scratch worktree, full new code, one rule broken at a time; the
worktree was removed afterwards):

| Rule broken | Failing tests |
|---|---|
| No keyword-rebuild discard | `..._discards_keyword_rebuild__STO_053` |
| Discard on every switch write, changed or not | `..._discards_keyword_rebuild__STO_053` |
| No epoch raise | both `__CFG_038` epoch tests |
| No hold for an invalid restrictive corpus row | `test_bad_corpus_rows_ignored_with_corpus_named__CFG_352` |
| No cross-key check in `with_corpus` | `test_cross_key_rule_on_corpus_over_user__CFG_352` |
| No barred-prefix check | all four `__CFG_036` cases |
| No per-leaf table merge | `test_corpus_layer_applies_only_to_named_corpus__CFG_003` |
| A user-held key takes the corpus value without the stricter rule | `test_user_held_key_with_valid_corpus_value__CFG_352__CFG_118` |

## Commands and results

| Command | Result |
|---|---|
| `timeout 300 uv run pytest tests/config/test_corpus_layer.py -q` | 18 passed, exit 0 |
| `timeout 600 uv run pytest tests/config tests/storage/test_copy.py tests/model tests/docs tests/tools -q` | 585 passed, exit 0 |
| `timeout 600 uv run --isolated --python 3.12 pytest tests/config tests/storage/test_copy.py tests/model tests/docs tests/tools -q` (3.12.16) | 585 passed, exit 0 |
| `timeout 600 uv run pytest tests/storage/test_corpus_store.py tests/storage/test_epoch.py tests/storage/test_registry.py -q` | 39 passed, exit 0 |
| `uv run ruff check` and `uv run ruff format --check` on the five files | clean, exit 0 |

Other agents were working in the tree, so the whole suite was not run (the coordinator runs it
before the commit).

## Error classes at the boundary (CFG-352)

| Error | Class | Test |
|---|---|---|
| A row with an unknown key, a key outside its layers (including fixed, assignment and barred keys), text that is not JSON, a wrong type, or a breaking cross-key rule | ignored with a `CFG_KEY_IGNORED` notice naming the corpus and a warning log line with key, layer, reason and corpus id, never a value; the layer below applies; an unknown row is kept | `test_bad_corpus_rows_ignored_with_corpus_named__CFG_352`, `test_cross_key_rule_on_corpus_over_user__CFG_352`, `__CFG_036`, `__CFG_037` |
| The same for a restrictive key | held at its held value (`held(key)` true) although the user layer has a looser valid value | `test_bad_corpus_rows_ignored_with_corpus_named__CFG_352` |
| The database read in `rows` or `facts` fails | fail that corpus's operation: not caught, so it leaves the read transaction as the store's code (`STO_DB_CORRUPT` for "database disk image is malformed"); another corpus's layer builds | `test_corpus_layer_read_failure_fails_that_corpus_only__CFG_352` |
| A write refused by `check_corpus_write` | fail the write with `COR_KEY_FIXED`, `CFG_KEY_NOT_WRITABLE`, `CFG_KEY_UNKNOWN` or `CFG_VALUE_INVALID`; nothing written, no epoch raise | `__CFG_036`, `__CFG_037`, `test_refused_writes_name_their_codes__CFG_038` |
| A failure after `set` and before commit | the transaction rolls back: no row, no epoch, no discard | `__CFG_038`, `__STO_053` |

No retry, pause or halt class arises here: the module has no job or retry loop.

## Deviations and assumptions

1. **`ConfigSnapshot.corpus_layer` property (added).** The plan puts the cross-key check
   (CFG-103) in `with_corpus` ("Cross-key rules (CFG-103) are evaluated on the corpus layer over
   the snapshot's effective values; a breaking rule ignores the corpus layer's keys of that
   rule"), but `corpus_notices` takes a `LoadedLayer`. The rows that `with_corpus` drops are
   listed in the layer it keeps, which the new read-only property returns, so
   `corpus_notices(snap.corpus_layer, ...)` reports them. `with_corpus` also logs each one.
2. **`CorpusLayer`, a `LoadedLayer` subclass with `corpus_id`.** `corpus_layer` returns one, so
   that `with_corpus` can name the corpus in its log lines (CFG-354: "Each ignored key logs at
   warning with key, layer and reason"; plan: "with key, layer, reason and corpus id").
   `userfile.py` is not changed. The return annotation stays `LoadedLayer`.
3. **`meta: CorpusMeta | None`** in place of `CorpusMeta`. `meta` supplies the fixed fact
   `corpus_uid`, which no P1 registry knows, so the fact is skipped. `None` is allowed for a
   caller with no metadata to hand.
4. **Order of the write checks.** `check_corpus_write` checks fixed keys, then assignment keys,
   then unknown, then barred prefixes, then JSON and validation. CFG-251 puts "the key is in the
   registry" before "not fixed". The plan's test needs `set("corpus_uid", ...)` to raise
   `COR_KEY_FIXED`, and CFG-122 says a write of `corpus_uid` "returns `COR_KEY_FIXED` ... from
   every writer". `corpus_uid` is not a registry key, so the fixed check comes first. For a
   registered fixed key the outcome is the same either way. An unregistered key under a barred
   prefix is `CFG_KEY_UNKNOWN` (CFG-251 step 2), and a registered one is
   `CFG_KEY_NOT_WRITABLE` with `detail.reason` `layer`.
5. **Order of the load checks.** Fixed, assignment and barred keys are `wrong_layer` before the
   unknown check, as the plan says ("adding ... the barred, fixed and meta checks before the
   registry's"). The layer check comes before the JSON decode, so that a non-JSON row of a
   user-only key is `wrong_layer`, as CFG-110's order requires.
6. **Cross-key rules on write are checked against the registry defaults.** CFG-103 says "A
   write that would break it is refused". `check_corpus_write` and `CorpusSettings.set` have no
   snapshot in the plan's signatures, so `registry.validate` checks against its defaults. A row
   that breaks a rule against the user value is still ignored at load (tested). The `config`
   and `corpus_configure` tools (P6), which hold the snapshot, will need the effective-value
   check. **Open point for the coordinator.**
7. **Stricter rule for non-`bool` keys.** For a key held by the user layer that also has a valid
   corpus value, the plan says "the stricter rule above applies (the general comparison of
   CFG-118 needs a per-key order, which P3 adds to `KeySpec` as `stricter`)". For `bool` keys
   the stricter value is the one equal to the held value. For other types the held (kept)
   resolution stands unless the two values are equal. This fails closed to the M0 behaviour
   until P3 adds the order.
8. **A corpus-held key reports `source` `default`**, as M0's held value does.
9. **Wrong-layer rows of a restrictive key hold it.** The corpus invalid set uses M0's rule:
   every ignore reason except `unknown` (`resolver.py`: `reason != "unknown"`). A planted row
   of a restrictive key, such as one under `budgets.`, therefore holds that key for that
   corpus's operations. This fails closed and is consistent with the user layer.
10. **`affects_queries` of an unknown key is true** (CFG-015: "A key whose effect on results is
    in doubt is marked `y`"). It matters only for `unset` of an unknown row. `corpus_uid`
    gives false.
11. **`unset` of a fixed or assignment key raises the write error** (`COR_KEY_FIXED`,
    `CFG_KEY_NOT_WRITABLE`), following CFG-122's "from every writer". `unset` of any other key,
    unknown keys included, deletes the row if one exists. This lets a planted or stale row be
    removed.
12. **The epoch is raised by every flagged `set`, even when the value is unchanged.** CFG-038
    says "When the key is marked `Aq = y` the same transaction raises the index epoch". The
    keyword-rebuild discard runs only when the stored value changes, compared as JSON values
    with their types kept (`1` is not `true`), or when a row is removed, per the plan's "a new
    value, or a row removed". Skipping the write of an unchanged value (CFG-252) is the tool's
    job (P6).
13. **The `sizing_tokenizer` fact is shown as the stored text.** Spec 02 gives its content as
    "(name, file sha256; MST-127)" but no encoding. Nothing writes the row in P1, and the key
    is not registered until P3. A fact value that fails the key's validation is skipped, with a
    warning that carries no value.
14. **The corpus layer logs every time it is built.** CFG-354 asks for one warning per ignored
    key at load. The layer is built per query (CFG-006), so a bad row logs on every query. The
    notices are once per session through the caller's `NoticeLog`. Rate-limiting the log lines
    belongs to the query path (P4) if it is wanted.
15. **CFG-123 (secret scan of written values) is not applied.** The plan's Task 6 does not list
    it, and spec 15's scanner is not in P1.
16. The test of a read failure replaces `txn.query` on the live read transaction, so the error
    passes through `read_txn`'s own translation. It asserts `STO_DB_CORRUPT`, the code the
    store gives that error.

## Not completed

Nothing in the task is left undone. Open for the coordinator: deviation 6, the write-time
cross-key check against effective values.
