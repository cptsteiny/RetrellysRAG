# M1 P1 fix batch FB-2 (review R3: R3-F1, R3-F2, R3-F3, R3-F7)

| | |
|---|---|
| Plan | `docs/plans/2026-11-29-m1-p1-storage-core.md` (Tasks 15, 6, 13) |
| Review | `docs/plans/reviews/m1-p1-r3-records-corpus-layer.md` |
| Implementer | `implementer`, 2026-12-01 |
| Commit | none (coordinator commits) |

## Files changed

| File | Change |
|---|---|
| `src/retrellysrag/storage/artifacts.py` | `set_status`: a tombstoned row refuses `stale` and `valid` (`ValueError`); a second `tombstoned` is a no-op that keeps the first `invalidated_at` and `invalid_reason`. The row is read first, so an unknown id is still `LookupError` |
| `src/retrellysrag/config/corpus_layer.py` | `check_corpus_write(..., effective: EffectiveView | None = None)`, passed to `KeyRegistry.validate(view=...)`; docstring says the defaults stand in only without a view |
| `src/retrellysrag/storage/settings.py` | `CorpusSettings.set(txn, key, value_json, *, effective=None)`, passed unchanged to `check_corpus_write` |
| `src/retrellysrag/config/resolver.py` | `_stricter`: for a non-`bool` held key, equal values or a corpus value equal to the held value apply as `corpus`; a kept value equal to the held value stands; otherwise the key's held value, source `default`. Module docstring updated |
| `src/retrellysrag/storage/documents.py` | `_CONTEXTS["reprocess"]` is `VERSION_ALWAYS | VERSION_REPROCESS` (no `source_mtime_ns`); `update_version` docstring says so |
| `tests/storage/test_artifacts.py` | new `test_tombstoned_changes_only_through_rewrite__DAT_164__DAT_165` |
| `tests/storage/test_documents.py` | `test_touch_and_reprocess_contexts__DAT_071` now asserts `reprocess` refuses `source_mtime_ns` and writes nothing (it asserted the opposite) |
| `tests/config/test_corpus_layer.py` | new `test_corpus_write_checked_on_effective_values__CFG_103__CFG_120`; new test-only restrictive enum key `t6r.policy` in its own registry `REG_POLICY` and `test_held_unordered_key_never_loosens_to_kept_value__CFG_116__CFG_118__D_105` |

## Requirements covered by passing tests

| Finding | Requirements | Test |
|---|---|---|
| R3-F1 | DAT-164, DAT-165 (spec 01 section 8.1) | `test_tombstoned_changes_only_through_rewrite__DAT_164__DAT_165`: tombstoned then `stale`/`valid` refused, row unchanged, `returnable` gives `{}` for `flag` and `exclude`; a second tombstone keeps the first time and reason; `rewrite` makes it `valid` again |
| R3-F2 | CFG-103, CFG-120 | `test_corpus_write_checked_on_effective_values__CFG_103__CFG_120`: (a) user `high = 100`, `low = 50` accepted by `check_corpus_write` and by `set`, stored, applied on load; (b) user `high = 3`, `low = 5` refused (`CFG_VALUE_INVALID`) by both, rows unchanged; (c) the corpus layer's own rows count (stored `high = 100` allows `low = 60`; then `high = 20` refused, rows unchanged); without a view the defaults still apply |
| R3-F3 | CFG-116, CFG-118, D-105 | `test_held_unordered_key_never_loosens_to_kept_value__CFG_116__CFG_118__D_105`: kept `always`, corpus `never` gives `never` after an unparseable file and after an invalid value; corpus `ask` gives the held `never` (source `default`); equal values apply; a process that starts with a broken file has `never` |
| R3-F7 | DAT-071 | `test_touch_and_reprocess_contexts__DAT_071` |

## Red run

The three test files were copied into a scratch worktree at HEAD (`git worktree add --detach
<scratchpad>/fb2-red HEAD`, removed afterwards with `git worktree remove --force`) and run with
`timeout 600 uv run pytest -q -p no:cacheprovider tests/storage/test_artifacts.py
tests/storage/test_documents.py tests/config/test_corpus_layer.py`:

```
>           with pytest.raises(ValueError, match="tombstoned"):
E           Failed: DID NOT RAISE ValueError
>           with pytest.raises(ValueError, match="source_mtime_ns"):
E           Failed: DID NOT RAISE ValueError
>       assert check_corpus_write("t6.pair.low", "50", registry=REG, effective=effective) == (
E       TypeError: check_corpus_write() got an unexpected keyword argument 'effective'
>           assert layered.get("t6r.policy") == "never"
E           AssertionError: assert 'always' == 'never'
FAILED tests/storage/test_artifacts.py::test_tombstoned_changes_only_through_rewrite__DAT_164__DAT_165
FAILED tests/storage/test_documents.py::test_touch_and_reprocess_contexts__DAT_071
FAILED tests/config/test_corpus_layer.py::test_corpus_write_checked_on_effective_values__CFG_103__CFG_120
FAILED tests/config/test_corpus_layer.py::test_held_unordered_key_never_loosens_to_kept_value__CFG_116__CFG_118__D_105
4 failed, 55 passed in 3.70s
exit 1
```

The tombstone test stopped at its first assertion, so the double-tombstone part was probed
separately in the same worktree (the `stale`/`valid` loop emptied, run on HEAD):

```
E       AssertionError: assert ('2026-11-21T...'second loss') == ('2026-11-20T... 'first loss')
1 failed in 0.30s
exit 1
```

The R3-F2 test fails on HEAD with a `TypeError` because the keyword did not exist; its
behavioural assertions (accept 50 over `high = 100`, refuse 5 under `high = 3`) are the ones the
review's probe P2 showed wrong on HEAD, through the defaults view.

## Commands and results

| Command | Result |
|---|---|
| `timeout 600 uv run pytest -q -p no:cacheprovider tests/storage/test_artifacts.py tests/storage/test_documents.py tests/config/test_corpus_layer.py` | 59 passed, exit 0 |
| `timeout 900 uv run pytest -q -p no:cacheprovider tests/storage tests/config` (Python 3.13) | 769 passed, 1 deselected, exit 0 |
| `timeout 900 uv run --isolated --python 3.12 pytest -q -p no:cacheprovider tests/storage tests/config` | interrupted at collection: `ERROR tests/storage/test_approvals.py`, exit 2. That file and `storage/approvals.py` belong to another agent and appeared while the run started; the file collected on a later check. Not my file, not fixed |
| `timeout 900 uv run --isolated --python 3.12 pytest -q -p no:cacheprovider tests/config tests/storage/test_artifacts.py tests/storage/test_documents.py` (every test that uses the changed code, by grep for `CorpusSettings`, `check_corpus_write`, `set_status`, `update_version`, `ArtifactRepo`, `DocumentRepo`, `with_corpus`) | 259 passed, exit 0 |
| `uv run ruff check <8 changed files>` | All checks passed, exit 0 |
| `uv run ruff format <8 changed files>` | 8 files left unchanged, exit 0 |

Other agents work in the tree (Task 8 on `storage/lease.py`; others on `approvals.py`,
`embeddings.py`, `protocols.py` and the `0002_m1.sql` migration during this batch), so only
`tests/storage` and `tests/config` were run, not the whole suite. The 3.13 run included their
uncommitted work as it stood then, and passed. The coordinator's whole-suite run before the
commit is the check for the combined tree.

## Deviations and assumptions

1. **Interface: two keyword arguments with defaults** (plan, Interfaces: "A task may add
   private helpers and keyword arguments with defaults"). `check_corpus_write(key, value_json,
   *, registry=None, effective=None)` and `CorpusSettings.set(txn, key, value_json, *,
   effective=None)`. Positional signatures are unchanged; existing callers behave as before.
   Tasks 19 and 20, and P6's `corpus_configure`, should pass a view.
2. **The view's name and type.** The dispatch suggested `effective: Mapping[str, object] | None`;
   I used the name `effective` with the type `EffectiveView | None`, the registry's protocol
   that `KeyRegistry.validate(view=...)` already takes (the review's suggestion). A
   `ConfigSnapshot` (for example `snap.with_corpus(current_layer)`) satisfies it, and so does a
   plain `Mapping` (its `get`). The view is the corpus's effective configuration *before* the
   write; `validate` overlays the new value (`_Overlay`), which is CFG-103's "the effective
   values the write would produce". A `Mapping` that omits a key gives `None` for it, not the
   default; a caller should pass a snapshot.
3. **R3-F3 rule.** CFG-116: "A held key takes the stricter of its held value and any valid
   value another layer gives"; CFG-118: "the kept value takes the held value's place". With no
   order for the type, I take: equal values apply (`corpus`); a corpus value equal to the
   held value applies (it is the strictest, so the stricter); a kept value equal to the held
   value stands; otherwise the held value, source `default`, as `_resolve` already reports for
   a key held by the corpus layer. `bool` keys are unchanged. P3's per-key order replaces it.
4. **R3-F1: a second tombstone is a no-op, not an error** (dispatch: "a second tombstone does
   not overwrite the first's `invalidated_at` and reason"). Change propagation may reach a
   tombstoned artifact again (review scenario), so raising there would fail an ordinary step.
   `stale` and `valid` on a tombstoned row raise `ValueError` naming `rewrite`. Tombstoned is
   detected by `status`, not by a null `text`. Task 20 should skip tombstoned artifacts in
   step 6 (review R3-F1), or catch nothing: the refusal is a programming error, not a
   retryable condition.
5. **R3-F7.** Read the plan's rule (`reprocess`: plus `VERSION_REPROCESS`) as `VERSION_ALWAYS`
   plus `VERSION_REPROCESS`, per DAT-071 ("For a file touched without a content change:
   `source_mtime_ns`") and the plan test text ("`source_mtime_ns` updates only in context
   `touch`"). No production caller passed `source_mtime_ns` in `reprocess`.
6. **Test-only key.** `t6r.policy` lives in its own registry `REG_POLICY` inside the test file,
   so `REG` and the other Task 6 tests are untouched.

## Error classes at the boundaries touched

No new boundary catches errors. The refusals added are programming or input errors:
`set_status` on a tombstoned row raises `ValueError` (fail the step, never retry);
`check_corpus_write` and `set` raise `RagError` `CFG_VALUE_INVALID` (refuse the write, nothing
stored, no epoch raised); `update_version` raises `ValueError` before any write.

## Not done

Nothing in scope is left. Findings R3-F4, R3-F5 and R3-F6 were not in this batch.
