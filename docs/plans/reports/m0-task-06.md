# M0 Task 6: Identifiers, hashes and timestamps

## Files

- Created: `src/retrellysrag/model/ids.py`, `src/retrellysrag/model/timefmt.py`, `tests/model/test_ids.py`.
- No other file touched. `tests/model/__init__.py` not created.

## Requirements covered by passing tests

MST-060, MST-061, MST-062, DAT-001, DAT-004 (11 tests in `tests/model/test_ids.py`).

## Encoding (D-101, master section 5)

`derive(kind, *parts, length)` = first `length` hex of SHA-256 over the UTF-8 bytes of
`json.dumps([kind, *parts], ensure_ascii=False, sort_keys=True, separators=(",", ":"))`.
Field order follows the master table:

| Identifier | Array | Prefix and length |
|---|---|---|
| source_id | `["source", corpus_uid, uri]` | `src_` 20 |
| source_version_id | `["source_version", source_id, content_sha256]` | `sv_` 20 |
| chunk_id | `["chunk", source_id, text_sha256, [heading...], chunker_version, occurrence]` | `ch_` 24 |
| artifact_id | `["artifact", kind, [sorted inputs], fingerprint, item_key or null]` | `ar_` 24 |
| entity_id | `["entity", corpus_uid, name, type]` | `en_` 20 |
| conflict_id | `["conflict", [sorted text_sha256s]]` | `cf_` 20 |
| golden_id | `["golden", corpus_uid, query]` | `gq_` 20 |
| item_id | `["work_item", job_id, role, [sorted inputs]]` | `wi_` 20 |

Interpretation choices where the master text is silent: an absent `item_key` is JSON `null`;
`occurrence` is a JSON integer (0 for the first occurrence); the artifact kind is a field
after the `"artifact"` tag. No disagreement between master section 5 and the plan interface.

## Golden values (fixed in the test)

Inputs: corpus_uid `01930000-0000-7000-8000-000000000001`, URI `file:///docs/café.md`,
heading path `["Guide", "Naïve 日本"]`, chunker `chunker-1`.

- source `src_651c5310b344afaa195d`
- source_version `sv_b894a1fda430e5d4b76c`
- chunk `ch_6b253225dd1b5105aa11f4ae` (occurrence 1: `ch_27fb1fb190ea96e1ab715871`; no headings: `ch_1a3749bd03fff4b0a08a1061`)
- artifact `ar_bcb4d9101411ca0a0eeb2859` (item key `item-ü`: `ar_375228a28c7b6b4773900569`)
- entity `en_973393382a9356d7599b` (`zoë`, `person`)
- conflict `cf_201918108df3a00b8953`
- golden `gq_e6d9968eceac1cffea7b` (`what is größe?`)
- item `wi_a238046c43abdf0e8871`

Cross-check: all values were computed with a throwaway script (scratchpad) that builds each
JSON text by hand as an f-string and hashes it with `hashlib`, without importing `ids.py`.
`test_golden_matches_independent_hand_built_bytes__MST_061` re-derives the source and chunk
goldens from literal JSON text inside the test. Inputs of sorted fields are given unsorted
in the test and give the same value.

## uuid7

RFC 9562 version 7 (48-bit ms, version 7, variant 10). Monotonic by the section 6.2 method:
when the clock does not advance (or steps back) the 74 random bits are incremented by a
random amount, with carry into the millisecond. Thread-safe. Test uses a fixed `now_ms`
far ahead of the real clock (year 2096) for 10,000 calls; a first version of the test used
1.7e12 and failed because earlier real-clock calls in the same process had already passed
it, which is the intended monotonic behaviour; the test, not the code, was corrected.

## Identifier table test

`test_identifier_forms_match_master__DAT_001` parses the table of section 5 (21 backticked
identifiers) and asserts `ID_PATTERNS` has exactly those keys. Evidence and conflict labels
(`E1`, `K1`) are not backticked identifiers and are not in `ID_PATTERNS`.

## Commands and results

- `uv run pytest tests/model/test_ids.py -q`: 11 passed.
- `uv run pytest -q --ignore=tests/model/test_errors.py --ignore=tests/model/test_notices.py`: 137 passed.
- `uv run ruff check src/retrellysrag/model/ids.py src/retrellysrag/model/timefmt.py tests/model/test_ids.py`: all checks passed.
- `uv run ruff format --check` on the same three files: already formatted.
- `uv run pytest -q` (whole suite): NOT green, through no fault of this task. Collection fails
  for `tests/model/test_errors.py` and `test_notices.py`, which belong to the concurrent
  Task 5 and import modules not yet written (`retrellysrag.model.notices`). Whole-repo
  `uv run ruff check` reports I001 import-order findings in those same two Task 5 test files.
  Re-run both whole-repo commands after Task 5 lands.

## Deviations and open issues

None against the specs. The coordinator should re-run the whole suite and whole-repo ruff
once Task 5 is complete.
