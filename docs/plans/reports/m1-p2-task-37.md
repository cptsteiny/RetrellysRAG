# M1 P2 Task 37: the processing fingerprint

Plan: `docs/plans/2026-12-10-m1-p2-ingestion.md`, "Task 37" (wave 5), choice 9, U15's review
focus. Spec: `docs/specs/03-ingestion.md` section 4 ("Processing fingerprint", "Secret rules
fingerprint", golden vector, `options` table). Decisions: D-101, D-114.

## Handed-over items

None handed over in the dispatch beyond the task text and the U15 review focus (D-114's bytes
against spec 03's golden vectors: float form, per-format `options`, keys at their defaults).

| U15 focus | How met | Test |
|---|---|---|
| Golden bytes and hashes | The three arrays' UTF-8 bytes are written out in the test from spec 03; the three SHA-256 values equal the plan's and the spec's | `test_golden_vectors__ING_045__MST_126` |
| Float form | `2` is written `2.0`; `1.15` stays `1.15` | same test; `test_option_values_are_read_from_the_settings_in_their_json_type__MST_126`; `test_processing_array_converts_and_refuses_unknown_option_keys__MST_126` |
| Per-format `options` | `OPTIONS` equals spec 03's table (read through `tests/support/spec_tables.py`); each key applies only to its formats | `test_options_table_matches_spec__MST_126`; `test_options_present_at_default_and_only_for_their_formats__ING_045`; `test_a_pdf_option_changes_a_pdf_and_leaves_a_docx_unchanged__ING_045` |
| Keys at their defaults | Absent settings enter at the default; the default equals the registry's while registered and spec 12 or spec 08's while not; giving the default explicitly changes no fingerprint | `test_defaults_match_the_registry_and_spec_12__ING_045`; `test_an_unregistered_key_at_its_default_changes_nothing__ING_045` |

## Files

Created, nothing else touched:

- `src/retrellysrag/ingest/fingerprint.py`: `OptionKey`, `OPTIONS` (24 rows, spec order, each with
  JSON type, applies-to tokens and default), `TOGGLE_KEYS`, `options_for`, `toggles_for`,
  `processing_array`, `processing_fingerprint`.
- `tests/ingest/test_fingerprint.py`: 15 tests.

Encoding is `model.ids.canonical_json(...).encode("utf-8")` then `hashlib.sha256`; no second
encoder. The secret rules slot is `RuleSet.fingerprint()`, which encodes `secret_rules_array`
(Task 4) with the same encoder.

## Requirement IDs now covered by passing tests

ING-045 and MST-126 (the byte form, D-114): all 15 tests, each named with one or both IDs. Their
map rows belong to Tasks 28 and 27, as the plan says.

## Red run (step 1)

Before `fingerprint.py` existed, `uv run pytest -n 0 tests/ingest/test_fingerprint.py -q`:

```
ImportError while importing test module '.../tests/ingest/test_fingerprint.py'.
tests/ingest/test_fingerprint.py:18: in <module>
    from retrellysrag.ingest import fingerprint as fp
E   ImportError: cannot import name 'fingerprint' from 'retrellysrag.ingest'
1 error in 0.08s
```

That red shows only that the module is new. The behaviour red is the planted-fault table below:
each fault was run against the finished tests, in a scratch worktree, and fails them. The golden
hashes passed on the first green run, so the implementation was not adjusted to fit them.
Two test-side slips found at the first green run (a table count of 25 for 24 rows, a column
index into a spec 12 row) were test bugs, fixed in the test.

## Guards and branches, with the test and the mutant

| Guard or branch | Test | Mutant it fails on |
|---|---|---|
| Whole float written `.0` (`_convert`, float) | `test_golden_vectors__...`, `test_option_values_are_read_...` | `number = float(value)` replaced by `number = value`: 4 failed |
| `options_for` converts (its own call) | `test_option_values_are_read_...`, `test_settings_are_not_changed__...` | conversion removed in `options_for` alone: 2 failed |
| `processing_array` converts (golden slot values given directly) | `test_golden_vectors__...`, `test_processing_array_converts_...` | conversion removed in `processing_array` alone: 2 failed |
| Unknown option key refused | `test_processing_array_converts_and_refuses_unknown_option_keys__...` | key accepted unconverted: 1 failed |
| A boolean is not an integer | `test_option_values_are_read_...` | `isinstance(value, bool)` check removed: 1 failed |
| A list is copied into its JSON form (no alias of the settings) | `test_option_values_are_read_...`, `test_settings_are_not_changed__...` | `return value` for lists: 2 failed |
| Applies-to filter | `test_options_present_at_default_...`, `test_a_pdf_option_changes_...` | `_applies` always true: 3 failed |
| Keys present at their default | `test_options_present_at_default_...`, `test_an_unregistered_key_at_its_default_...` | keys omitted unless set: 4 failed |
| `git_file` row never applies in M1 | `test_options_present_at_default_...` (no format has the key) | row tagged `all`: 3 failed |
| Table equals spec 03 (type, applies to) | `test_options_table_matches_spec__MST_126` | `hex_min` type `integer`: 9 failed |
| Defaults equal registry or spec | `test_defaults_match_the_registry_and_spec_12__ING_045` | `use_git_tag` default false: 3 failed |
| `ocr` resolves off without the extra | `test_toggles_resolve_as_spec_03_states__...`, `test_each_slot_changes_...` | `ocr_installed` ignored: 3 failed |
| `formulas` resolves off without a provider | same tests | `formulas_provided` ignored: 3 failed |
| Slot order | golden test | chunker and sizing slots swapped: 2 failed |
| Injection version slot read from the rule set | `test_each_slot_changes_...` | constant `"1"`: 2 failed |
| Sizing tokenizer slot | `test_each_slot_changes_...` | constant `chars4`: 1 failed |

## Planted-fault record

Every fault was applied to a copy of the new `fingerprint.py` (or the named file) in a scratch
worktree made with `git worktree add --detach <scratch dir> HEAD`, with the new test copied in,
and run with `PYTHONPATH=<scratch dir>/src <repo>/.venv/bin/python -m pytest -n 0
tests/ingest/test_fingerprint.py -q`. The worktree was removed with `git worktree remove --force`
(`git worktree list` shows only the main tree). The unmutated worktree run: 14 passed (before
the sort test was added); the final test file: 15 passed in the tree.

| Fault (one-line change) | Result |
|---|---|
| `src/retrellysrag/model/ids.py` `ensure_ascii=False` to `True` (plan's fault) | 1 failed: `test_golden_vectors__ING_045__MST_126` |
| `ids.py` `sort_keys=True` to `False` (plan's fault) | 2 failed: golden, `test_fingerprint_is_the_hash_of_the_encoded_array__...` |
| `ids.py` separators `(", ", ": ")` | 3 failed: golden, option values, hash of the encoded array |
| `fingerprint.py` float conversion removed in `_convert` (plan's fault, shared form) | 4 failed |
| `options_for` conversion removed | 2 failed |
| `processing_array` conversion removed | 2 failed |
| `_applies` always true | 3 failed |
| keys omitted unless set | 4 failed |
| `ocr` ignores `ocr_installed` | 3 failed |
| `formulas` ignores `formulas_provided` | 3 failed |
| chunker and sizing slots swapped | 2 failed |
| injection version constant | 2 failed |
| bool accepted as integer | 1 failed |
| `hex_min` type row `integer` | 9 failed |
| `use_git_tag` default false | 3 failed |
| list not copied | 2 failed |
| unknown option key accepted | 1 failed |
| `git_file` row applies to all | 3 failed |
| sizing slot constant | 1 failed |
| `security/secrets.py` `_ALLOW_KEYS` gains `reason` (the spec's "reason is left out") | 1 failed: golden |
| `security/secrets.py` `sorted(rules.disabled)` to `list(rules.disabled)` | with two ids the golden test failed in 3 of 6 runs (hash-seed order). A second test, `test_disabled_rules_are_sorted_by_code_point_in_the_bytes__ING_045`, with ten ids, failed in 4 of 4 runs |

No test was merged, sped up or rewritten: all are new, in a new file.

## Commands run and results

- `uv run pytest -n 0 tests/ingest/test_fingerprint.py -q`: 15 passed.
- `uv run ruff check src/retrellysrag/ingest/fingerprint.py tests/ingest/test_fingerprint.py`:
  all checks passed; `uv run ruff format --check` on both: already formatted.
- `uv run pytest --suite pipeline` on Python 3.13.18: 997 passed in 24 s.
- `uv run pytest tests/tools -q`: 503 passed (scans of timing, launches, environment reads see no
  new form).
- `uv run pytest tests/docs/test_publishable.py -n 0 -q`: 167 passed.
- Not run: the whole tree, the serial pass, Python 3.12 (other agents work in the same tree; the
  coordinator runs them per wave). None of the 15 tests is marked: each takes about 5 ms and
  starts no process.

## Error classes

`fingerprint.py` catches nothing. A setting of the wrong JSON type is a `TypeError` naming the key
and never the value (tested for integer, float, string, boolean, list and NaN); an option key
outside the table is a `ValueError` (tested); an unknown format id is a `KeyError` (tested). All
are errors the configuration layer already refuses, so none means retry, pause or halt: they fail
the caller's unit. No class maps "everything else".

## Deviations and assumptions

1. **Two extra keyword parameters.** Spec 03 resolves `ocr` and `formulas` to `"off"` when the
   `[ocr]` extra or a formula-providing parser is not installed (ING-132). The plan's
   `processing_fingerprint` signature has no input for that, and `Parser` carries no capability
   for formulas. I added a function `toggles_for(settings, *, ocr_installed, formulas_provided)`
   and two keyword-only parameters of `processing_fingerprint`, `ocr_installed` and
   `formulas_provided`, each defaulting to `False` (true for M1: no OCR or layout parser ships).
   Task 27 passes the real values and owns the test of the missing-extra notice. Existing
   callers keep working. Spec text read: "`ocr` and `formulas` are `"off"` when set `off` or when
   what they need is not installed".
2. **`secret_rules_array` is not imported by `fingerprint.py`.** The plan says to import it; the
   fingerprint needs only `RuleSet.fingerprint()`, which calls it. An import used by nothing is
   dead code, so only the test imports it (from `security.secrets`). The dependency direction is
   as the plan states.
3. **`ingest.git.max_history_commits` is registered** (`config/keys_ingest.py`), unlike the plan's
   list of unregistered keys. Only `ingest.ocr.engine`, `ingest.ocr.min_confidence` and
   `conflicts.scope_keys` are unregistered; the test asserts exactly those three and reads their
   defaults from spec 12 and spec 08 (`conflicts.scope_keys` is spec 08's row, in its order).
4. **`OPTIONS` rows hold a default** beside the plan's (key, JSON type, applies to), since the
   table is where a not-yet-registered key's default lives. Applies-to is a tuple of tokens
   (`all`, `format:<id>`, `capability:<name>`, `source:<kind>`).
5. **Unknown `format_id`** raises `KeyError` from the format table; discovery has already
   chosen a known format.
6. **`conflicts.scope_keys` is read through `IngestSettings.get`, but `IngestSettings.from_view`
   (in `ingest/formats.py`, not mine) reads only `ingest.*` keys.** Once `conflicts.scope_keys` is
   registered, a user's value never reaches `IngestSettings` and the fingerprint stays at the
   default: a scope change would not mark versions stale (a stale-derived-value risk). No change
   was made (outside my files). Proposed: when the key is registered (spec 08's milestone),
   `from_view` also reads it, with a test that a changed `conflicts.scope_keys` changes a
   fingerprint. The coordinator should give this an ID and a home (CLAUDE.md rule 11).
7. The spec states the toggles' `ocr` value `"on"` for `auto`; with `auto` and the extra installed
   the value is `"on"`, with `force` `"force"` (tested).

## CH rows proposed

None: no plan, spec or kickoff text changed.

## Not completed

Nothing in the task. The coordinator-level runs (whole tree, serial pass, Python 3.12) were not
run.
