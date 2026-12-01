# M1 P1 Task 5: Record types and protocols (implementer report)

| | |
|---|---|
| Task | Task 5 of `docs/plans/2026-11-29-m1-p1-storage-core.md` |
| Date | 2026-11-30 |
| Result | Built, and every test of the requested paths passes on 3.12 and 3.13. The five M0 tests that failed on the new registry are fixed in `tests/config/test_registry.py` and `tests/test_milestone_scope.py`, which the coordinator added to Task 5's files (see "Blocker, resolved"). Not committed, as the dispatch said |

## Files

| File | Change |
|---|---|
| `src/retrellysrag/model/data.py` | new: the 21 literals and 16 frozen dataclasses (15 records plus `DocumentCommit`), and the literal check at construction |
| `src/retrellysrag/storage/protocols.py` | adds `KeywordTable`, the nine value types, `KeywordIndex` and `VectorIndex` |
| `src/retrellysrag/storage/__init__.py` | the lazy table and `__all__` export the two protocols, `KeywordTable` and the nine value types (tuple `INDEX_NAMES`); `PROTOCOLS` is unchanged |
| `src/retrellysrag/config/keys_m1.py` | new: `M1_SPECS`, the 16 keys of the plan's table |
| `src/retrellysrag/config/registry.py` | `default_registry()` returns `KeyRegistry([*M0_SPECS, *M1_SPECS])` |
| `tests/model/test_data.py` | new |
| `tests/config/test_keys_m1.py` | new |
| `tests/storage/test_protocols.py` | the nine value types added to `STORAGE_RESULT_TYPES`; three new tests; `M1_INDEX_PROTOCOLS` kept apart from `PROTOCOL_NAMES` |
| `tests/config/test_registry.py` | the appendix patch (coordinator decision): `REGISTERED_KEYS`, spec 12 sections 5.1 to 5.3, spec 01 section 14 as an owner table, CFG-007's M1 prefixes |
| `tests/test_milestone_scope.py` | RDM-101 (coordinator decision, option (a)): explicit `M1_KEYS`; allowed set `M0_KEYS \| M1_KEYS`; planted later keys of M2, M3 and M4 |

## Requirements covered by passing tests

| Test | IDs |
|---|---|
| `tests/model/test_data.py::test_record_fields_equal_spec_tables__STO_320` (field lists parsed from spec 01 sections 2.1 to 2.3, 3, 4 and 8.1; physical additions checked against spec 02 section 5; `TableRecord` and `TableCell` against the `tables` and `table_cells` rows, with "box" expanded to `x0`, `y0`, `x1`, `y1`) | STO-320 |
| `::test_the_field_parse_is_not_vacuous__STO_320`, `::test_document_commit_fields__STO_320` | STO-320 |
| `::test_records_frozen_and_typed__STO_320` (frozen; every annotation resolves; only builtins, `typing`, `collections.abc` and `model.data` types; the checker refuses a planted `pathlib.Path`) | STO-320 |
| `::test_literals_equal_spec_enums__STO_320` (21 literals parsed from their spec cells) | STO-320 |
| `::test_literal_fields_checked_at_construction__STO_320` (the `ValueError` names the field, never the value) | STO-320 |
| `tests/storage/test_protocols.py::test_index_protocols_exported_and_runtime_checkable__STO_320` | STO-320 (SR-15, SR-26) |
| `::test_protocol_annotations_name_no_numpy_or_sqlite3_type__MST_041__STO_320` (the M0 seven and the two new protocols; AST import check; the checker refuses a planted `numpy` class, `sqlite3.Row` and `sqlite3.Connection`) | MST-041, STO-320 |
| `::test_index_protocol_returns_are_allowed_types__MST_041` | MST-041 |
| `tests/config/test_keys_m1.py::test_m1_keys_match_spec_12_rows__CFG_100` (type, enum, default, layers, class, `Aq`, takes effect parsed from CFG-007's table, label; registry holds every M0 and M1 key once) | CFG-100 |
| `::test_spec_12_parse_is_not_vacuous__CFG_100`, `::test_m1_specs_are_keyspecs__CFG_100` | CFG-100 |
| `::test_m1_keys_match_owner_tables__CFG_061` (spec 02 section 20, spec 01 section 14) | CFG-061 |
| `::test_m1_key_ranges__CFG_102` | CFG-102 |
| `::test_corpus_keys_allow_corpus_layer__CFG_001` | CFG-001 |

## Red run (before any production code)

`uv run pytest tests/model/test_data.py tests/config/test_keys_m1.py -p no:cacheprovider -q`, exit 2:

```
E   ImportError: cannot import name 'data' from 'retrellysrag.model' (.../src/retrellysrag/model/__init__.py)
E   ModuleNotFoundError: No module named 'retrellysrag.config.keys_m1'
ERROR tests/model/test_data.py
ERROR tests/config/test_keys_m1.py
```

`uv run pytest tests/storage/test_protocols.py -p no:cacheprovider -q`, exit 1:

```
E           assert 'KeywordIndex' in ['Registry', 'CorpusStore', 'OriginalsStore', 'JobQueue', 'WorkerLease', 'Maintenance', ...]
E           AttributeError: module 'retrellysrag.storage.protocols' has no attribute 'KeywordIndex'
E           AttributeError: module 'retrellysrag.storage.protocols' has no attribute 'KeywordIndex'
FAILED tests/storage/test_protocols.py::test_index_protocols_exported_and_runtime_checkable__STO_320
FAILED tests/storage/test_protocols.py::test_protocol_annotations_name_no_numpy_or_sqlite3_type__MST_041__STO_320
FAILED tests/storage/test_protocols.py::test_index_protocol_returns_are_allowed_types__MST_041
3 failed, 61 passed in 3.66s
```

Every new test reads code that did not exist, so the in-tree run before the change is the run on the old code (none of the Task 5 files had been edited by anyone else). After the code went in, one test of mine failed for a test bug: a runtime-protocol `isinstance` result is cached per class, so the "missing method" case now uses a separate class.

## Commands and results

| Command | Result |
|---|---|
| `uv run pytest tests/model/test_data.py tests/config/test_keys_m1.py tests/storage/test_protocols.py -p no:cacheprovider -q` | exit 0, 76 passed |
| `uv run pytest tests/model tests/config tests/storage/test_protocols.py tests/docs tests/test_milestone_scope.py -p no:cacheprovider -q` (3.13) | exit 1: 327 passed, the 5 failures of "Blocker" |
| `uv run --isolated --python 3.12 pytest` (same paths) | exit 1: 327 passed, the same 5 failures |
| `uv run pytest tests/storage/test_protocols.py` on 3.13 and 3.12 (re-run) | exit 0, 64 passed on each |
| `uv run pytest tests/storage tests/cli tests/api tests/tools` (3.13) | exit 1: 843 passed, 37 failed. Every failure is in files of Tasks 4 and 7, which were mid-edit (`test_m1_schema.py`, `test_schema.py`, `test_migrate.py`, `test_registry.py`, `test_slots.py`, `test_worker.py`, `test_multiprocess.py`, `test_reopen_after_crash.py`). The one in my file, `test_importing_storage_is_cheap_and_cycle_free__MST_040`, was an `ImportError: cannot import name 'CORPUS_SUBDIRS' from 'retrellysrag.storage.corpus'` from Task 4's half-written `registry.py`; it passed when re-run. Reported, not fixed |
| Scratch worktree at HEAD with only the Task 5 files and the proposed `test_registry.py` fix copied in: `uv run --isolated pytest tests/config tests/model tests/storage/test_protocols.py tests/docs` | exit 0, 313 passed. The worktree is removed |
| `uv run ruff format` and `uv run ruff check` on the eight Task 5 files | format exit 0 (3 files reformatted); check exit 0 |
| After the coordinator decision: `uv run pytest tests/config tests/test_milestone_scope.py tests/model tests/storage/test_protocols.py -p no:cacheprovider -q` | 3.13 exit 0, 304 passed; `uv run --isolated --python 3.12 pytest` (same paths) exit 0, 304 passed |
| `uv run ruff format` and `uv run ruff check` on `tests/config/test_registry.py` and `tests/test_milestone_scope.py` | format exit 0 (unchanged); check exit 0 |

Other agents were working in the tree (Tasks 4, 7 and 9), so I ran my own test directories, not the whole suite.

## Blocker, resolved: five M0 tests failed on the new registry

The plan has Task 5 change `default_registry()` to load the M1 keys. Five M0 tests assert the registry holds M0 keys only, and their files are not in Task 5's ownership row. They fail on 3.12 and 3.13:

| Test | Why it fails |
|---|---|
| `tests/config/test_registry.py::test_takes_effect_table__CFG_007` | hard-coded M0 prefixes; expects `call` for `ingest.history.*` (CFG-007's table says `job`) and for `hardware.*` (`restart`) |
| `::test_registry_matches_spec_12__CFG_905` | `assert keys == M0_KEYS`, and it reads section 5.1 only |
| `::test_owner_table_decides__CFG_061` | reads only spec 02 section 20; `KeyError: 'ingest.history.searchable'` (its owner is spec 01 section 14) |
| `::test_numeric_defaults_are_labelled__MST_026` | reads section 5.1 only (`KeyError`); counts a `Derived` default as non-numeric |
| `tests/test_milestone_scope.py::test_no_capability_of_a_later_milestone__RDM_101` | `later_keys(default_registry()) == []` against a hard-coded `M0_KEYS` |

Spec 12's own text expects this: "later keys added to CFG-905 and CFG-919 as they enter" (section 12). It is a gap in the plan's file-ownership row, not a spec conflict. I did not edit either file.

**Proposed fix for `tests/config/test_registry.py`, checked.** The appendix holds the full patch. It passes with the Task 5 files in a scratch worktree at HEAD (313 passed), and it is formatted and passes lint. It adds `REGISTERED_KEYS = M0_KEYS | M1 keys`, reads spec 12 sections 5.1 to 5.3, strips an owner's trailing note from a default ("(0 no limit)", "(derived)"), extends CFG-007's prefixes, reads spec 01 section 14 as an owner table, and counts a derived `int` as labelled.

**`tests/test_milestone_scope.py` needs a coordinator decision.** It is not only a stale list: its planted test `test_scope_checks_fail_on_planted_later_capabilities__RDM_101` uses `data.keyword.trigram` and `data.vectors.db_dtype` as examples of later-milestone keys, so adding the M1 keys to the allowed set breaks that test too. The phase map gives "RDM-101's check" to P7. Options:

| Option | Effect |
|---|---|
| (a) Allowed set = M0 keys plus `M1_SPECS`; planted examples change to keys of M2 or later (for example `data.neardup.max_clusters`, which spec 12 section 13 puts in M2, and `tiers.t2.*`) | Smallest change; the check stays live through M1 |
| (b) Read each key's milestone from spec 12 section 13 and allow keys up to the current milestone | More robust, but a parser of prose; better done in P7 with the rest of RDM-101's check |

I recommended (a) now, with (b) left to P7.

**Coordinator decision (2026-11-30).** Task 5 may change both files: apply the patch, and take option (a). Done:

- `tests/config/test_registry.py`: the appendix patch, applied unchanged.
- `tests/test_milestone_scope.py`: `M1_KEYS` is an explicit list of the 16 P1 keys, like `M0_KEYS`, and not read from `keys_m1`. A list read from `M1_SPECS` would let any key added there pass, which is a weaker check. `later_keys` now allows `M0_KEYS | M1_KEYS`. A later M1 task adds its keys to the list on purpose. The planted examples are keys that spec 12 section 13 places later, each checked there: `data.neardup.max_clusters` (M2 row: "`data.neardup.max_clusters`"), `tiers.t2.original_weight` (M2: "`tiers.t2.*`"), `models.provenance` (M2), `tiers.pin` (M3) and `budgets.monthly.cap_usd` (M4: "`budgets.*`"). The old examples `tiers.tier`, `data.keyword.trigram`, `data.vectors.db_dtype` and `data.ann.min_recall` are all M1 keys under section 13 (the `tiers.tier` key, and "the other `data.*`"), so none can stand for a later milestone in M1. For each planted key the test asserts that it is not in the allowed set, and that `later_keys` reports it both alone and added to the shipped registry. It also asserts that an unregistered `data.keyword.not_a_key` is refused, so the allowed set is a list and not a prefix.
- **The check still fails on a later key.** In a scratch worktree at HEAD with the Task 5 files, I appended `data.neardup.max_clusters` (an M2 key) to `M1_SPECS` and ran `uv run --isolated pytest tests/test_milestone_scope.py`. Exit 1: `test_no_capability_of_a_later_milestone__RDM_101` failed with `assert ['data.neardup.max_clusters'] == []`. The planted-capability test also failed in that run, with `ValueError: duplicate key`, because its own plant of the same key collided with the registry's. That comes from the experiment, not from the check. The worktree is removed.

## Deviations and assumptions

| # | Point | Spec text read | What I did |
|---|---|---|---|
| 1 | The plan says `SourceVersion` has "27 fields from `source_version_id` to `searchable`" | Spec 01 section 2.1 lists 26 | 26 spec fields plus `ingest_state`; the test parses the spec, which decides |
| 2 | Nullability is not in the plan | M0's `0001_base.sql` columns; Task 4's table for `tables` and `table_cells`; spec 01 "null" wording | `T \| None` where the column is nullable; `title`, `mimetype`, `authority_class` optional as in M0's `sources`; `TableCell.page` optional |
| 3 | `VcsKind = Literal["git"]` added (not in the plan's list) | Spec 01 section 4: "`vcs_kind` (`git`)" | Typed like `os_meta_kind`; its values are test-checked |
| 4 | Plain dataclasses, positional fields in spec order, no `kw_only`; only the plan's physical additions have defaults | Plan Task 5 | Unchanged from the plan. A record with 27 fields is easy to build wrongly by position; repositories may want keywords |
| 5 | The literal check is one mixin `__post_init__` over every literal-typed field (an optional literal accepts `None`). `DocumentCommit` has no literal field and is not checked | Plan step 3: "a `ValueError` names the field, never the value of a text field" | The message is `"<Class>.<field> is not one of its allowed values"` for every field, so no value is ever shown |
| 6 | `hardware.search_threads` is a `Derived` default whose rule is the owner's text `0 (automatic: physical cores, at most 4)`; `compute` returns 0; basis `CAL` | Spec 02 section 20 "0 (automatic: physical cores, at most 4) `[CAL]`"; spec 12 5.2 "0 (derived)"; CFG-014 lists it as a derived default; the plan says "registered only; applied by P6's entry points" | 0 stays the "automatic" value P6 turns into a thread count, and `config explain` reports the source as derived. If the reviewer prefers the computed core count, it needs a physical-core probe (no standard-library call gives physical cores) |
| 7 | `ingest.history.*` take effect at `job` | CFG-007's table: "`job`: ... `ingest.*`" | The plan's table gives no point for these three keys |
| 8 | Ranges are CFG-102's defaults only: every count at least 0, `_pct` 0 to 100. `0` is allowed for batch sizes, block rows and `max_open_vector_files` | CFG-102; spec 12 open point 9 ("no per-key ranges" the owners do not state) | A 0 batch size makes no sense; an owner bound would be a spec change |
| 9 | Spec 02 section 18 lists `KeywordIndex.rebuild` and `VectorIndex.compact`; the plan's protocols have neither | Plan Task 5 (`rebuild_keyword_index` is Task 21's `Maintenance` method; compaction is `rebuild(compact=True)`) | Followed the plan; noted for the R1 review because section 18's list and the protocols differ |
| 10 | Methods of both protocols carry short docstrings (choice 2 on `publish`, `tombstone`, `rebuild` and `delete_space`; the notices on `search` and `search_dense`; `trigram_search`'s `ValueError`; `available`) | Plan Task 5 | Plan's text |
| 11 | Extra tests beyond the plan's list: the parser checks, `DocumentCommit`'s fields, the construction check, the owner-table match (CFG-061) and ranges (CFG-102) | | Each names its ID |
| 12 | `test_keys_m1` pins the 16 key names of the plan's table (`P1_KEYS`) | Plan Task 5 | A key added later in M1 updates that set on purpose |
| 13 | Files outside the plan's ownership row for Task 5: `tests/config/test_registry.py` and `tests/test_milestone_scope.py` | Coordinator decision of 2026-11-30 (an ownership gap in the plan) | Changed only as "Blocker, resolved" describes |
| 14 | RDM-101's allowed set is `M0_KEYS \| M1_KEYS`, with both explicit lists in the test. The check stays strict for M2 and later, and for any M1 key no task has registered | RDM-101: "A milestone's tests run and pass with every capability the map places in a later milestone absent"; spec 12 section 13 | Reading the milestones from spec 12 section 13 is left to P7 (the phase map gives "RDM-101's check" to P7) |

## Not done

- The whole suite was not run (parallel agents in the tree). The storage failures listed under "Commands and results" belong to Tasks 4 and 7.

## Appendix: the patch applied to `tests/config/test_registry.py`

```diff
@@ -5,6 +5,7 @@
 import pytest
 
+from retrellysrag.config.keys_m1 import M1_SPECS
 from retrellysrag.config.registry import (
@@ -17,6 +18,7 @@
 from tests.support.spec_tables import (
     CONFIG_SPEC,
+    SPECS,
     STORAGE_SPEC,
@@ -48,7 +50,11 @@
     "data.querylog.busy_timeout_ms",
 }
 
+# The keys registered so far: M0's and those M1 P1 adds (`keys_m1`, spec 12 section 13).
+REGISTERED_KEYS = M0_KEYS | {s.key for s in M1_SPECS}
+DATA_SPEC = SPECS / "01-data-model-and-provenance.md"
 
+
 def _code(exc: pytest.ExceptionInfo[RagError]) -> str:
@@ -103,8 +109,15 @@
 def _spec_12_rows() -> dict[str, dict[str, object]]:
     rows: dict[str, dict[str, object]] = {}
-    for cells in table_rows(section_lines(CONFIG_SPEC, "### 5.1 ")):
-        keys = _expand_keys(cells[0])
+    lines = [
+        line
+        for heading in ("### 5.1 ", "### 5.2 ", "### 5.3 ")
+        for line in section_lines(CONFIG_SPEC, heading)
+    ]
+    for cells in table_rows(lines):
+        if not cells[0].startswith("`"):
+            continue  # the header rows of 5.2 and 5.3
+        keys = _expand_keys(cells[0].split(" (")[0])
@@ -119,10 +132,15 @@
             defaults = [_parse_default(t) for t in _split_top(cells[2])]
+            # an owner's note on the value ("0 no limit", "derived") is not the default
+            defaults = [(re.sub(r"\s*\([^)]*\)$", "", d), lit) for d, lit in defaults]
             if len(defaults) == 1:
                 defaults = defaults * len(keys)
         layers = set(re.findall(r"\b[UCPQ]\b", cells[3].split("(")[0]))
-        assert len(types) == len(keys) == len(defaults), cells
+        if not len(types) == len(keys) == len(defaults):
+            # a row of a later milestone in a shape this parser does not read
+            assert not set(keys) & REGISTERED_KEYS, cells
+            continue
@@ -449,9 +467,9 @@
         if s.key.startswith("data.sqlite.") or s.key == "data.querylog.busy_timeout_ms":
             expected = "connection"
-        elif s.key.startswith("data.text."):
+        elif s.key.startswith(("data.text.", "data.keyword.", "data.vectors.", "ingest.")):
             expected = "job"
-        elif s.key.startswith("data.worker."):
+        elif s.key.startswith(("data.worker.", "hardware.")):
             expected = "restart"
@@ -462,9 +480,9 @@
     keys = {s.key for s in reg.keys()}
-    assert keys == M0_KEYS
-    # Registry and section 5.1 agree for the M0 set; the other rows of the section belong to
-    # later milestones (spec 12 section 13) and are not in the registry yet.
+    assert keys == REGISTERED_KEYS
+    # Registry and section 5 agree for the registered set; the other rows belong to later
+    # milestones or phases (spec 12 section 13) and are not in the registry yet.
@@ -476,8 +494,10 @@
-        if isinstance(spec.default, Derived):
+        if isinstance(spec.default, Derived) and spec.type == "text":
             assert spec.default.rule == row["default"], key
+        elif isinstance(spec.default, Derived):  # a number shown with "(derived)"
+            assert spec.default.rule.startswith(f"{row['default']} ("), key
         else:
@@ -507,11 +527,23 @@
+def _spec_01_rows() -> dict[str, tuple[str, str, bool]]:
+    """Key rows of spec 01 section 14, with its `integer` written as `int`."""
+    rows: dict[str, tuple[str, str, bool]] = {}
+    for cells in table_rows(section_lines(DATA_SPEC, "## 14. ")):
+        names = code_names(cells[0])
+        if not names or "." not in names[0]:
+            continue
+        default, lit = _parse_default(cells[2])
+        rows[names[0]] = ({"integer": "int"}.get(cells[1], cells[1]), default, lit)
+    return rows
+
+
 def test_owner_table_decides__CFG_061() -> None:
     reg = default_registry()
-    rows_02 = _spec_02_rows()
+    rows_02 = {**_spec_02_rows(), **_spec_01_rows()}
     for spec in reg.keys():
-        assert re.search(r"spec (02|12) section", spec.owner), spec.key
+        assert re.search(r"spec (01|02|12) section", spec.owner), spec.key
@@ -559,8 +591,7 @@
     for spec in reg.keys():
-        default = spec.default
-        numeric = isinstance(default, int | float) and not isinstance(default, bool)
+        numeric = spec.type in ("int", "number")  # a derived count is labelled too
         if numeric:
```
