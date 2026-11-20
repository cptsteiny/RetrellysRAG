# M0 Task 5: Errors and notices

## Files

Created: `src/retrellysrag/model/errors.py`, `model/notices.py`, `model/codes_shared.py`,
`storage/codes.py`, `config/codes.py`, `mcp/codes.py`, `cli/codes.py`,
`tests/model/test_errors.py`, `tests/model/test_notices.py`. No other file changed.

## Design

- Each `codes.py` exports `CODES: tuple[ErrorDef, ...]`. `catalog()` (cached) imports the
  five modules by name inside the function (they import `ErrorDef` from `errors.py`, so a
  module-level import would be circular; no dynamic import, SEC-305) and merges them with
  `_merge`, which raises `ImportError` on a duplicate code or an unknown prefix.
  Later tasks add codes to their package's `codes.py`; no change to `errors.py` is needed.
- `codes_shared.py` holds the COR_ and OPS_ codes; `PLG_USAGE` is in `cli/codes.py`.
- Messages are `str.format` templates, cut to 300 characters; a missing field reads
  `(unspecified)` so an error path never crashes. Hints are static.
- `make_error` refuses a notice code (ValueError); `make_notice` refuses an error code
  unless `also_notice` is set; unknown code is `LookupError`.

## Tests and IDs covered (all pass)

MST-100, MST-101, MST-083, MST-201, STO-287 (spec 02 section 16 table parsed from the
markdown: 22 rows; kind, retryable and hint text equal), API-034, API-033 (retryable flags).

## Commands

- `uv run pytest -q`: 161 passed in 0.45s (includes the Task 3 ast scans).
- `uv run ruff check`: All checks passed!
- `uv run ruff format --check`: 58 files already formatted.

## Deviations

1. `ErrorDef` has a sixth field `also_notice: bool = False`. `CFG_FILE_INVALID` is a notice
   while a layer loads (CFG-112) and an error elsewhere (CFG-113, CFG-260); the plan's
   `kind` literal holds one value. It is kind `error` with `also_notice=True`. Defaulted,
   so the plan's interface still works.
2. The spec 02 table has 22 codes, not 21 (my first miscount; the test asserts 22).
3. Added `lookup(code)` and `render_message()` helpers in `errors.py` (used by notices).

## Open issues

- Hints for codes whose owner spec gives no text (API_INVALID_PARAMETER, API_UNKNOWN_PARAMETER,
  API_CURSOR_INVALID, CFG_*, COR_*, OPS_*, PLG_USAGE) are mine, naming the next call or
  command (API-034). Spec text used where it exists: API-006, API-112, CFG-113, COR-301.
- Codes spec 10 uses that are not in the plan's list and are not defined here:
  `OPS_APPROVAL_PENDING` (API-100 notice), `API_DEPRECATED` (API-163), `CFG_SETTING_HELD`.
  Task 22 and later tasks add them to `mcp/codes.py` or `config/codes.py`.
- The plan lists `STO_*` kinds via the spec table only; STO notices are rejected by
  `make_error` by design.
- Not committed.
