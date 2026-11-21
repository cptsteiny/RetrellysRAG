# M0 Task 21: Tool specs, input schemas and parameter validation

Status: tests pass on macOS (uv-managed Python 3.13). Not committed.

## Files

Created: `src/retrellysrag/mcp/toolspec.py`, `schema.py`, `validate.py`, `catalog.py`,
`tests/support/fixture_tools.py`, `tests/api/__init__.py`, `tests/api/test_toolspec.py`,
`tests/api/test_validate.py`, this report. No existing file was changed.

## Requirements covered by passing tests

API-010 (names, catalog rejects bad or duplicate names, toolset filter, fixture commands),
API-011 (generated schema equals a hand-written dict; valid JSON Schema), API-012, API-013,
API-014 (null is absent, `ConfigDefault` follows the user layer), API-015 (one-of groups, at-most-one
groups, per action), API-016 (4,096 characters, 1,000 items, stated limits override), API-017
(unknown parameter wins, no corpus named), API-018 (loose schema, owner code returned).

## Commands

- `uv run pytest -q tests/api`: 43 passed, exit 0.
- `uv run ruff check src/retrellysrag/mcp tests/api tests/support/fixture_tools.py`: exit 0.
- `uv run ruff format --check` on the same paths: exit 0.
- Whole suite `uv run pytest -q`: 600 passed, 2 deselected, 2 xfailed (it included the other
  implementers' files as they stood). A whole-repo `ruff check` showed findings only in
  `tests/storage/test_copy.py` and `test_maintenance.py` (Task 20's files).

## Decisions inside the task

- `HandlerContext` in `ToolSpec.handler` is a string annotation with `# noqa: F821`; Task 22 may
  replace it with a `TYPE_CHECKING` import.
- Schema: `required` is omitted when empty; a `string` carries `maxLength` 4096 and a `list`
  `maxItems` 1000 (API-016); `cursor` `maxLength` 512; `date`/`timestamp` carry `format`;
  `slug` and `corpus_ref` carry the `Slug` pattern. An owner-checked row (`owner_code`) has its JSON
  type only (API-018). A `ConfigDefault` writes no `default` into the schema.
- Integer parameters accept an integral float (`4.0` becomes `4`); a boolean is never an integer.
- Group errors name the group as `a/b` in `detail.parameter` (API-015 notation).
- With `cfg` of `None`, a `ConfigDefault` parameter is left absent (no guess at a value).
- Owner checks (`COR_ID_INVALID` for `slug`) use `storage.registry.validate_corpus_id` inside the
  fixture only. `mcp/` imports neither `sqlite3` nor `storage`.

## Plan point to watch (no contradiction found, but a tension)

API-017 orders validation as schema, access, then owner checks. The plan's `Engine.call` order is
`validate_params`, then corpus resolution. `validate_params` therefore runs both schema and owner
checks first. To keep API-017 exact, `validate.py` also exports `validate_schema(tool, raw, cfg)`
and `check_owner_params(tool, params)`; Task 22 can call them around corpus resolution.

## What Task 22 must supply

1. `retrellysrag/mcp/cursor.py` with `encode_cursor(tool, params, position)` and
   `decode_cursor(cursor, tool, params)`. `fixture_tools._page` imports them lazily (only when a
   cursor is given or more rows remain) and passes the validated params, position = int offset.
   `t_page` pages are not exercised by any Task 21 test.
2. `HandlerContext` with the attributes the fixture handlers read: `ctx.notices` (a list that
   `t_echo` appends a `STO_NO_WORKER` notice to) and `ctx.engine.settings.data_home` (read by
   `t_gate`; it writes `<data home>/tmp/<target>.done`, nothing on `dry_run`).
3. The gate, summary and corpus resolution: `ToolSpec.gate`, `summary`, `names_corpus` are set on
   `t_gate` (`every_call`, summary text) and `t_echo` (`names_corpus`); `corpus_ref` parameters are
   the engine's to resolve. `t_echo` also marks `read_only`; `t_page` `paged` with
   `error_codes=("API_CURSOR_INVALID",)`. `result_schema` is `{}` on every fixture tool (Task 22
   or 23 fills it if API-181 needs it).
4. `FIXTURE_COMMANDS` is `dict[tuple[str, ...], tuple[str, str | None]]` (command path to
   tool name and positional parameter or None). Task 24 may reshape it; it is the only user.
