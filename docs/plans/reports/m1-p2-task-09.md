# M1 P2 Task 9: Ingestion keys and error codes

Plan: `docs/plans/2026-12-10-m1-p2-ingestion.md`, Task 9 (wave 2). Requirements: ING-352 (with
CH-044's three codes), CFG-060, CFG-061, CFG-102, CFG-103, CFG-116 (ingest keys), TIR-061 and
OPS-080 (the two notices). Python 3.13. Nothing committed.

## Result

Done, with two open items for the coordinator (section "Decisions the coordinator must make"):
`ingest.parsers.<format_id>` is not registered, and the shape of `ingest.scope.path_rules` entries
is one I chose. Everything else of the task is implemented and tested.

- 59 `ingest.*` keys registered in `config/keys_ingest.py` (`INGEST_SPECS`), aggregated by one line
  in `default_registry()`. Types, defaults, layers, class, Aq, takes-effect and ranges are read back
  from spec 12 section 5.3 and the owner tables by the test, not restated.
- 22 `ING_*` codes in `ingest/codes.py` (ING-352's list), `TIR_EMBED_QUEUED` in `tiers/codes.py`,
  `OPS_APPROVAL_PENDING` in `model/codes_shared.py`, all merged by `model/errors.py`'s `catalog()`.
- 23 new tests (16 in `tests/config/test_keys_ingest.py`, 7 in `tests/ingest/test_codes.py`); 48 of
  48 planted faults on them are caught (table below); 8 more cover the tests I changed.

## Items handed over by the dispatch

| Item | How met | Test |
|---|---|---|
| Secret-scan settings of `RuleSet` against the `ingest.secrets.*` keys (names and defaults) | Names and defaults agree (table below). One mismatch of range, not of name: see "Mismatches in `security/secrets.py`" | `test_secret_scan_settings_agree_with_the_rule_set__SEC_060` |

Mismatches in `security/secrets.py` (not edited, as asked):

1. Names and defaults agree: `ingest.secrets.entropy.min_length` 20 = `entropy_min_length`,
   `.base64_min` 4.0 = `entropy_base64_min`, `.hex_min` 3.0 = `entropy_hex_min`,
   `ingest.secrets.max_line_chars` 100000 = `max_line_chars`; types int, float, float, int agree;
   `load_rules` reads exactly those names.
2. Range: CFG-102 makes counts and thresholds "at least 0", and the registry allows 0 for the four
   keys; `load_rules` raises `ValueError` ("must be a positive int/float") for 0 on all four
   (`_number` requires `value > 0`). A registered-valid 0 would make the scan fail to load its rules.
   The spec gives the keys no bound, so the registry follows CFG-102; either `_number` accepts 0 or
   spec 15 states the bound. Needs the coordinator's or the secrets reviewer's call.
3. `load_rules` lets `RecursionError` (a regex of 5,000 opening parentheses) and `OverflowError`
   (`a{99999999999}`) escape: `_compile` catches only `re.error`. The registry's validators catch
   both (tested), but a value that reaches `load_rules` another way would crash it.

## Files

Created: `src/retrellysrag/config/keys_ingest.py`, `src/retrellysrag/ingest/codes.py`,
`src/retrellysrag/tiers/codes.py`, `tests/config/test_keys_ingest.py`, `tests/ingest/test_codes.py`.

Changed, in the task's list: `src/retrellysrag/config/registry.py` (the aggregator line and its
docstring), `src/retrellysrag/model/codes_shared.py` (`OPS_APPROVAL_PENDING`),
`src/retrellysrag/model/errors.py` (two imports and two list entries in `catalog()`).

Changed, **not in the task's list** (registering keys breaks tests that count or scan the registry;
see Deviations 1 and 2): `tests/support/spec_tables.py` (adds the explicit `P2_INGEST_KEYS`),
`tests/test_milestone_scope.py` (`ALLOWED_KEYS`), `tests/config/test_registry.py`,
`tests/config/test_keys_m1.py`, `tests/config/test_corpus_layer.py`,
`tests/config/test_userfile.py`.

## The red run (step 1)

First run, before any source file existed:

```
tests/ingest/test_codes.py:15: in <module>
    from retrellysrag.ingest.codes import CODES
E   ModuleNotFoundError: No module named 'retrellysrag.ingest.codes'
ERROR tests/ingest/test_codes.py
```

That is only the API being new. Second run, with the three modules present but empty
(`CODES = ()`, `INGEST_SPECS = ()`), so the behaviour is what fails: 17 failed, 4 passed (the 4 are
the spec-parse sanity tests, `test_ingest_messages_are_short_and_pathless__API_034` over an empty
tuple and `test_key_specs_are_well_formed__CFG_100` over an empty tuple).

```
FAILED test_every_ingest_code_has_message_retryable_hint__ING_352   assert set() == {'ING_CASE_CO...INVALID', ...}
FAILED test_errors_and_notices_build_through_the_catalogue__ING_352 LookupError: unknown error or notice code 'ING_FILE_UNREADABLE'
FAILED test_document_failed_hint_names_retry_failed__ING_352        KeyError: 'ING_DOCUMENT_FAILED'
FAILED test_write_step_notices_registered__TIR_061                  KeyError: 'TIR_EMBED_QUEUED'
FAILED test_embed_queued_lives_in_tiers_codes__TIR_061              assert [] == ['TIR_EMBED_QUEUED']
FAILED test_ingest_keys_match_spec_12_table__CFG_060                assert set() == {'ingest.chun...kenizer', ...}   (59 keys missing)
FAILED test_derived_defaults_of_the_ingest_keys__CFG_014            KeyError: 'ingest.url.user_agent'
FAILED test_m7_keys_are_not_registered__CFG_060                     'ingest.ocr.min_chars_per_page' not in registry
FAILED test_ingest_keys_match_owner_tables__CFG_061                 assert 0 >= 40
FAILED test_ingest_key_ranges__CFG_102                              assert 0 >= 30
FAILED test_layers_and_writers_of_the_ingest_keys__CFG_002          CFG_KEY_UNKNOWN: ingest.sources does not exist
FAILED test_overlap_tokens_at_most_ten_percent_of_target__CFG_103   CFG_KEY_UNKNOWN: ingest.chunk.target_tokens ...
FAILED test_overlap_rule_at_load_ignores_both_keys__CFG_103         ('ingest.chunk.target_tokens', 'user', 'unknown') ignored, not invalid_value
FAILED test_pattern_keys_refuse_values_that_do_not_compile__CFG_103 CFG_KEY_UNKNOWN: ingest.secrets.allowlist ...
FAILED test_pattern_key_unreadable_at_load_is_ignored_and_held__CFG_110  reason 'unknown', not 'invalid_value'
FAILED test_security_keys_are_restrictive_with_held_values__CFG_116 assert 0 == 13
FAILED test_secret_scan_settings_agree_with_the_rule_set__SEC_060   KeyError: 'ingest.secrets.entropy.min_length'
```

`OPS_APPROVAL_PENDING` is absent before the task: `git show HEAD:src/retrellysrag/model/codes_shared.py`
holds it 0 times. (`test_write_step_notices_registered__TIR_061` stops at the first absent code,
`TIR_EMBED_QUEUED`, in the red run; the planted fault S02 and S01 below show the `OPS` half fails
by itself.)

## Keys checked against the specs

Source of each expectation: spec 12 section 5.3 (rows; the test parses them), section 6.1 (the
"Ingest security" row), section 13 (milestone rows), CFG-007 (takes effect: every `ingest.*` key is
`job`), and the owner tables (spec 01 section 14, spec 03 section 20, spec 15 section 20). `Aq` is
`n` for all 59. Layers: U user, C corpus. Class as spec 12.

| Keys | Type, default | Layers | Class | Range |
|---|---|---|---|---|
| `ingest.sources` | list of tables, empty | C | B | none |
| `ingest.originals.store` | bool, true | U C | B | |
| `ingest.originals.warn_bytes` | int, 10 GiB | U | A | at least 0 |
| `ingest.origin.read_os_metadata`, `.redact_query` | bool, true, false | U | A | |
| `ingest.locator.affix_chars` | int, 32 | U | A | at least 0 |
| `ingest.ignore.default_excludes` | list of text, the 14 of ING-017 (equal to `ingest/ignore.py`'s `DEFAULT_EXCLUDES`) | U C | B | |
| `ingest.unknown_text_as_plaintext`, `ingest.language.detect` | bool, true, true | U C | B | |
| `ingest.limits.max_file_bytes`, `.parse_timeout_s` | int, 104857600, 300 | U C | B | at least 0 |
| `ingest.parse_workers`, `ingest.retries` | int, 0 (auto), 2 | U C | B | at least 0 |
| `ingest.sync.on_removed` | enum `remove`, `report`; `remove` | U C | B | |
| `ingest.sync.max_removed_fraction` | number, 0.5 | U C | B | 0 to 1 |
| `ingest.sync.min_removed_for_guard` | int, 20 | U C | B | at least 0 |
| `ingest.url.max_bytes`, `.max_redirects`, `.min_refetch_minutes` | int, 52428800, 5, 60 | U C | B | at least 0 |
| `ingest.url.allow_private` | bool, false | U only | S, restrictive | |
| `ingest.url.user_agent` | text, derived `RetrellysRAG/<version>` (the package version) | U C | B | |
| `ingest.git.max_history_commits` | int, 20000 | U C | B | at least 0 |
| `ingest.special.tables`, `.figures_extract`, `.figures_describe` | bool, true, false, false | U C | B | |
| `ingest.special.ocr`, `.formulas` | enum `auto`, `off`, `force`; enum `auto`, `on`, `off`; `auto`, `auto` | U C | B | |
| `ingest.ocr.min_chars_per_page` | int, 20 (M1, CH-047) | U C | B | at least 0 |
| `ingest.tables.wide_columns`, `.summary_rows` | int, 12, 3 | U C | B | at least 0 |
| `ingest.pdf.strip_running_headers`, `.heading_size_ratio` | bool, number; true, 1.15 | U C | B | ratio at least 0 |
| `ingest.notebook.include_outputs` | bool, false | U C | B | |
| `ingest.dates.body_scan_chars`, `.body_max_candidates` | int, 20000, 10 | U C | B | at least 0 |
| `ingest.scope.path_rules`, `ingest.tags.path_rules` | list of tables, empty | U C | B | `scope.path_rules`: each `regex` compiles |
| `ingest.scope.metadata_keys` | list of text, empty | U C | B | |
| `ingest.scope.use_git_tag` | bool, true | U C | B | |
| `ingest.chunk.tokenizer` | text, derived "embedder's at creation" (`chars4`, see Assumption 4) | C (fixed) | F | |
| `ingest.chunk.target_tokens`, `.overlap_tokens` | int, 350, 0 | U C | B | at least 0; CFG-103: overlap at most 10 % of target |
| `ingest.chunk.max_tokens`, `.min_tokens` | int, 512, 60 | U C | B | at least 0 |
| `ingest.chunk.sentence_splitter` | enum `builtin`, `pysbd`; `builtin` | U C | B | |
| `ingest.code.max_error_fraction` | number, 0.3 | U C | B | 0 to 1 |
| `ingest.refresh.startup_check_budget_ms` | int, 1500 | U C | B | at least 0 |
| `ingest.secrets.mode` | enum `off`, `report`, `mask`, `skip`; `mask` | U C | S, restrictive, held `skip` | |
| `ingest.secrets.allowlist`, `.rules.extra` | list of tables, empty | U C | S, restrictive, held empty | checked by `load_rules` |
| `ingest.secrets.rules.disabled` | list of text, empty | U C | S, restrictive, held empty | |
| `ingest.secrets.entropy.min_length`, `.base64_min`, `.hex_min` | int, number, number; 20, 4.0, 3.0 | U C | S, restrictive, held = default | at least 0 |
| `ingest.secrets.max_line_chars` | int, 100000 | U C | S, restrictive, held = default | at least 0 |
| `ingest.injection.mode` | enum `flag`, `off`; `flag` | U C | S, restrictive, held `flag` | |
| `ingest.injection.allow_paths` | list of text, empty | U C | S, restrictive, held empty | |
| `ingest.limits.max_archive_bytes`, `.max_archive_ratio` | int, 1 GiB, 100 | U C | S, restrictive, held = default | at least 0 |

Not registered, by section 13 (checked by `test_m7_keys_are_not_registered__CFG_060`, which also
reads the M7 row of the milestone table): `ingest.layout.*` (3), `ingest.ocr.engine`,
`ingest.ocr.min_confidence`, `ingest.watch.*` (4), `ingest.schedule.interval_minutes`. Already
registered by P1 (`keys_m1`): `ingest.history.*`. Not registered, see Decision 1:
`ingest.parsers.<format_id>`. The 13 class S keys are exactly the "Ingest security" row of
section 6.1 (`ingest.secrets.*`, `ingest.injection.*`, `ingest.limits.max_archive_*`,
`ingest.url.allow_private`), and exactly the keys flagged restrictive.

Every key row of section 5.3 is read by the test's own parser; the
test fails if a row's key, type, enum, default, layers, class or Aq differs from the registry
(`test_ingest_keys_match_spec_12_table__CFG_060`) or if the owner table's type, enum or default
differs (`test_ingest_keys_match_owner_tables__CFG_061`, 40 or more defaults compared).

## Codes checked against the specs

ING-352 lists 22 `ING_` codes (the test reads them from the spec row and fails on any difference);
retryable is read from the row too.

| Code | Kind | Retryable |
|---|---|---|
| `ING_FILE_UNSTABLE`, `ING_FILE_UNREADABLE`, `ING_URL_FETCH_FAILED` | error | **true** (the only three) |
| `ING_CASE_COLLISION` (ING-019 warning), `ING_MASS_REMOVAL_BLOCKED` (ING-041, "reported per root and is not fatal") | notice | false |
| `ING_SOURCE_NOT_FOUND`, `_SOURCE_INVALID`, `_NO_SOURCES`, `_UNSUPPORTED_FORMAT`, `_FILE_TOO_LARGE`, `_SCAN_FAILED`, `_DOCUMENT_FAILED`, `_PARSE_FAILED`, `_PARSE_TIMEOUT`, `_URL_CONTENT_TYPE`, `_NETWORK_DENIED`, `_GIT_UNAVAILABLE`, `_NO_MATCH`, `_SELECTOR_INVALID`, `_FILTER_INVALID`, `_TOKENIZER_MISSING`, `_ROOT_NAME_FIXED` | error | false |
| `TIR_EMBED_QUEUED` (spec 04 notice table, TIR-061) | notice | false |
| `OPS_APPROVAL_PENDING` (spec 13 notice table, OPS-080) | notice | false |

`ING_DOCUMENT_FAILED`'s hint names `retry_failed` (ING-352, CH-054), in plain words rather than
backticks because `tests/model/test_errors.py::test_hints_name_the_next_step__API_034` treats a
backticked snake_case token as a tool name. `TIR_EMBED_QUEUED`'s hint names `job_cancel` with
pause; its message carries `{estimate}` and `{basis}`. `OPS_APPROVAL_PENDING`'s hint asks the user
to run `retrellys approve`; its message carries `{approval_id}` and `{estimate}`. The spec gives no
hint text for the `ING_` codes; the hints are mine and each names the next step.

Error classes at the boundaries this task adds:

| Boundary | Error | Class |
|---|---|---|
| Key validators of `allowlist`, `rules.extra`, `scope.path_rules` | `ValueError` from `load_rules`; `RecursionError`, `OverflowError` from `re.compile`; `re.error` (scope) | fail the write (`CFG_VALUE_INVALID`, not retryable); at load: ignore the key, held when restrictive (CFG-110, CFG-116) |
| same | any other exception | propagates (a defect), tested |
| `ING_FILE_UNSTABLE`, `ING_FILE_UNREADABLE`, `ING_URL_FETCH_FAILED` | retry (ING-292, ING-063) | retryable true |
| every other `ING_` error | fail the document or call, no retry | retryable false |
| `ING_CASE_COLLISION`, `ING_MASS_REMOVAL_BLOCKED` | warn in the run report, the run goes on | notice |

## Guard, test and mutant table

Each mutant is a one-line change to `src/` in a scratch worktree of HEAD with the task's files
copied in; the test files named were run there with the project's interpreter, `PYTHONPATH` set to
the worktree's `src` and bytecode writing off (a first pass used stale bytecode of a same-size
mutant and was discarded).

| Guard or branch | Test that fails without it | Mutant |
|---|---|---|
| CFG-103 overlap rule | `test_overlap_tokens_at_most_ten_percent_of_target__CFG_103`, `test_overlap_rule_at_load_ignores_both_keys__CFG_103` | M01 `OVERLAP_MAX_PERCENT` 10 to 20; M02 rule always true |
| `allowlist` validator | `test_pattern_keys_refuse_values_that_do_not_compile__CFG_103`, `test_pattern_key_unreadable_at_load_is_ignored_and_held__CFG_110` | M03 validator removed |
| `rules.extra` validator | `test_pattern_keys_refuse...` | M04 removed |
| `scope.path_rules` validator, its compile and its class check | `test_pattern_keys_refuse...` | M05 removed; M07 `re.compile` removed; M08 `RecursionError` not caught |
| `RecursionError`, `OverflowError` mapped to a refusal | `test_pattern_keys_refuse...` | M06 only `ValueError` caught |
| Unknown errors propagate | `test_pattern_validators_do_not_swallow_unknown_errors__CFG_103` | N1 loader check catches `Exception`; N2 scope check catches `Exception` |
| Restrictive flag of the 13 S keys (CFG-116) | `test_security_keys_are_restrictive_with_held_values__CFG_116`, `test_pattern_key_unreadable_at_load...`, `test_secret_scan_settings_agree...` | M09 `restrictive=False`; M19 class B |
| Held values | `test_security_keys_are_restrictive...` | M10 `secrets.mode` held `mask`; M26 `injection.mode` held `off`; M27 `allow_private` held true |
| `allow_private` user layer only | `test_layers_and_writers...`, `test_ingest_keys_match_spec_12_table` | M11 corpus layer added |
| `ingest.sources` corpus layer only | same | M24 user layer added |
| M7 keys absent | `test_m7_keys_are_not_registered__CFG_060`, `test_ingest_keys_match_spec_12_table` | M12 `ingest.watch.poll_seconds` added |
| Every M1 key present | `test_ingest_keys_match_spec_12_table` | M13 `startup_check_budget_ms` removed |
| Defaults | `test_ingest_keys_match_spec_12_table`, `..._owner_tables__CFG_061`, `test_secret_scan_settings_agree...` | M14 heading ratio 1.2; M15 retries 3; M16 `hex_min` 3.5; M28 `min_length` 21; M23 `.env.*` dropped |
| Ranges | `test_ingest_key_ranges__CFG_102` | M17 fraction maximum dropped; M20 count minimum 1; M22 enum widened |
| Takes effect `job` | `test_ingest_keys_match_spec_12_table` | M21 `call` |
| Derived defaults | `test_derived_defaults_of_the_ingest_keys__CFG_014` | M18 literal user agent; M25 tokenizer rule value |
| Aggregator | 12 tests | R01 `INGEST_SPECS` left out |
| Retryable flags | `test_every_ingest_code_has_message_retryable_hint__ING_352` | C01, C04, C07, C08 |
| Notice kinds | same, `test_errors_and_notices_build_through_the_catalogue__ING_352` | C03, C06, T02, S02 |
| A code missing or renamed | same | C05, E01, E02 |
| `retry_failed` in the hint | `test_document_failed_hint_names_retry_failed__ING_352` | C02 |
| Empty hint | `test_every_ingest_code_has_message_retryable_hint__ING_352` | C09 |
| `TIR_EMBED_QUEUED`, `OPS_APPROVAL_PENDING` hint and message fields | `test_write_step_notices_registered__TIR_061` | T01, T03, S01, S03 |
| Catalogue merge of the two new modules | `test_write_step_notices...`, `test_every_ingest_code...` | E01, E02 |

48 mutants in all (M01 to M28, C01 to C09, T01 to T03, S01 to S03, E01, E02, R01, N1, N2); each
failed at least one test, none survived. The commands ran from a scratch directory outside the
repository and their output is summarised in this table, not stored.

## Planted faults for tests I changed outside the new files

| Test | Change | Fault, command, result |
|---|---|---|
| `tests/config/test_corpus_layer.py::test_facts_of_unregistered_keys_are_skipped__CFG_037` | The `sizing_tokenizer` fact is read now that `ingest.chunk.tokenizer` is registered; the embed-assignment fact is still skipped | F1 `corpus_layer.py`: keep a fact of an unregistered key; F2: `sizing_tokenizer` fact not read. That one test, run in a scratch worktree: both fail it |
| `tests/config/test_userfile.py::test_no_credential_written__CFG_032` | Keys of `P2_INGEST_KEYS` (names with `token` or `secret`) are exempt, no others | U1 add `ingest.chunk.api_token`; U2 add `data.keyword.password`: both fail it |
| `tests/config/test_registry.py::test_registry_matches_spec_12__CFG_905`, `::test_owner_table_decides__CFG_061` | P2 keys skipped there (their rows have shapes this parser cannot read; `test_keys_ingest.py` checks them); `_expand_keys` handles `.rules.extra` | R1 P1 default 10000 to 10001; R2 `rules.extra` named with a doubled prefix; R4 P1 default 366: all fail both tests (and `test_keys_m1.py`) |
| `tests/config/test_keys_m1.py::test_m1_keys_match_spec_12_rows__CFG_100` | The final key-set assertion adds `P2_INGEST_KEYS` | R3 an unlisted key (`watch.poll_seconds`) registered: fails it and `test_milestone_scope.py` (RDM-101, both tests) |
| `tests/test_milestone_scope.py` (RDM-101) | `ALLOWED_KEYS` adds `P2_INGEST_KEYS` | R3 as above |

## Commands and results

- `uv run pytest -n 0 tests/ingest/test_codes.py tests/config/test_keys_ingest.py -q`: 23 passed.
- `uv run pytest --suite config --suite pipeline --suite docs -q` (Python 3.13.18, parallel): 1,350
  passed. One earlier run of the same command showed 4 failures in
  `tests/security/test_gitcmd.py` (a file another agent was editing at that moment, `security/gitcmd.py`
  also modified in the tree); the next run passed. Not mine, not touched.
- `uv run pytest tests/test_milestone_scope.py tests/model tests/api tests/cli tests/tools -q`: 671
  passed. Also `tests/storage/test_m1_schema.py` and `test_busy_cap.py` (they read the registry): passed.
- `uv run ruff check src tests`: all checks passed. `uv run ruff format --check` on every file I
  created or changed: already formatted.
- `uv run pytest tests/docs/test_publishable.py -n 0 -q`: 167 passed, run after the last edit of this report.
- The full parallel run and `--serial` are left to the coordinator, as the dispatch says. Python
  3.12 not run.

## Deviations and assumptions

1. **Tests outside the task's file list changed.** Registering keys breaks tests that count or scan
   the registry: `test_milestone_scope.py` (`ALLOWED_KEYS`), `test_registry.py` (`REGISTERED_KEYS`,
   CFG-905, CFG-061), `test_keys_m1.py` (final key-set assertion), `test_corpus_layer.py` (its test-only
   `ingest.chunk.tokenizer` spec duplicated the real one: removed, and one test now reads the
   fact), `test_userfile.py` (CFG-032's name scan). The new explicit list `P2_INGEST_KEYS` in
   `tests/support/spec_tables.py` follows `M1_KEYS`'s rule (explicit, so a later-milestone key fails).
   Spec text read: `.claude/rules/testing.md` "Shared working tree" and `spec_tables.py`'s own comment
   ("A later M1 task adds its keys here on purpose"). No other agent had these files modified.
2. **`test_registry.py` skips the P2 keys in CFG-905 and CFG-061 loops.** Their spec rows use shapes
   that parser reads for M0 and P1 only (a `;` between types, `10 GiB`, `ING-017`, "list of
   tables"). The checks for the same keys, with a parser that reads them, are
   `test_ingest_keys_match_spec_12_table__CFG_060` and `test_ingest_keys_match_owner_tables__CFG_061`.
3. **Ranges.** CFG-102 says "Spec 12 states no per-key bound the owners do not: each milestone's plan
   fills a key's bounds from its owner's requirement text". Specs 03 and 15 state no bound except
   the overlap rule, so every count, size, duration and number is at least 0, the two fractions are 0
   to 1, and `ingest.pdf.heading_size_ratio` and the two entropy thresholds (numbers the default
   range does not name) are at least 0. No upper bound anywhere. Not a spec text; a reading of CFG-102.
4. **`ingest.chunk.tokenizer` derived default is `chars4`.** The row says "embedder's at creation",
   which needs spec 09's profile (P3). MOD-075 gives a corpus whose tokenizer file is not on disk
   the `chars4` counter, so the derived rule answers with that until P3. The corpus layer already
   shows the corpus's real `sizing_tokenizer` fact through this key (CFG-037), and a write returns
   `COR_KEY_FIXED` through a check that is not in this task.
5. **`ingest.url.user_agent` is `Derived`** (rule text `RetrellysRAG/<version>`, value
   `RetrellysRAG/<package version>`), so the header never carries a literal `<version>`. The row
   does not say "(derived)".
6. **Held values of the security keys** (spec 12 section 6.1 states the effect, "Ingestion, sync and
   URL fetching ... are refused", not a value): `mode` `skip`, `injection.mode` `flag`,
   `allow_private` false, lists empty, and the numeric tuning keys their default (no owner states a
   stricter value). While held, no scan or fetch runs, so a held value is never used.
7. **Pattern-list validators.** `allowlist` and `rules.extra` are validated by calling
   `security.secrets.load_rules` (lazy import, public function) so the registry accepts exactly what
   the scan loads; messages are fixed text and never carry the value (CFG-123, tested with a marker).
   This makes `config` import `security` at validation time.
8. **Task 37's text** lists `ingest.git.max_history_commits` among keys "not yet registered"; Task 9's
   test text and spec 12 section 13 (`ingest.*` except the M7 keys) register it, so it is
   registered. Task 37 enters it at the same default either way.
9. **`ingest.special.ocr`, `.formulas`, `.figures_*`** are registered as M1: section 13's M7 row names
   "Layout, OCR (except `ingest.ocr.min_chars_per_page`...)", which I read as the `ingest.ocr.*`
   family, since the toggles feed the processing fingerprint's `toggles` slot in M1 (spec 03 section 4,
   golden vector). If the owner means the `ocr` toggle is M7, remove it from `INGEST_SPECS` and
   `P2_INGEST_KEYS`.

## Decisions the coordinator must make

1. **`ingest.parsers.<format_id>` is not registered.** `KeySpec.__post_init__` refuses a
   `<format_id>` placeholder ("not checked before M1") and `_PLACEHOLDERS` has no entry for it;
   CFG-043 says the check applies from M1 against "a format id of spec 03". The ids are an open set
   (`code:<language>` per bundled grammar plus the `[codepack]` extra; the segment `code:python`
   needs a quoted key), and `config` cannot import `ingest.formats` (Task 15, later). Options:
   (a) `config/registry.py` gets a `format_id` checker over a tuple of ING-100's ids held in
   `config/` (and Task 15's test asserts it equals `FORMATS`' keys), with the `code:` family matched
   by a prefix test; (b) the registry takes the check from a callable the ingest package installs;
   (c) register the key as `ingest.parsers.<name>` (departs from the spec's key name).
   Recommendation: (a). It needs `registry.py` beyond the aggregator line, so I stopped there. The
   pin is read by Task 15 (`parser_for`), whose ING-102 test names `ingest.parsers.text`; until then
   that key reads as an unknown key. `tests/config/test_keys_ingest.py` names the key in
   `PENDING_PLACEHOLDER_KEYS`; remove it there and from nowhere else when registered (add to
   `P2_INGEST_KEYS`).
2. **Entry shape of `ingest.scope.path_rules`.** Spec 03 ING-181 says "each a glob or regular
   expression over the relative path with a key and a value that may use captures" and names no
   fields. The registry checks only: each entry is a table; a `regex` or `glob` field is text; a
   `regex` compiles. Task 25 must read `regex`, `glob`, `key` and `value` or the spec must name the
   fields; I propose spec 03 section 20 names them (a spec change for the coordinator, not made).
   `ingest.tags.path_rules` ("glob to tags") has no shape check at all.

## Proposed CH rows

None: no plan, spec or kickoff text was changed. If the coordinator takes Decision 2, a row for
`docs/specs/03-ingestion.md` (ING-181, section 20: the `path_rules` entry fields) is needed; if Decision 1 (a), one for spec 12 CFG-043
(the id list's home).

## Not completed

Nothing of the task's list. Not done by choice, reported above: `ingest.parsers.<format_id>`
(Decision 1), the full parallel and serial runs and Python 3.12 (the coordinator's).
