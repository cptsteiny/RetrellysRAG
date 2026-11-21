# M0 Task 22: Engine facade, result envelope, notices and cursors

Status: tests pass on macOS (uv-managed Python 3.13). Not committed.

## Files

Created: `src/retrellysrag/engine/facade.py`, `engine/session.py`, `engine/approval.py`,
`src/retrellysrag/mcp/envelope.py`, `mcp/cursor.py`, `tests/api/test_engine.py`,
`tests/api/test_envelope.py`, `tests/api/test_cursor.py`, `tests/support/engine_fixtures.py`
(`make_engine`, `cli_ctx`, `FakeConfirmer`, `VALID_PARAMS`), this report.
Changed: `mcp/codes.py` (added notice `API_DEPRECATED`), `tests/support/fixture_tools.py`
(`result_schema` on every fixture tool, own fields only; reserved fields come on top).

## Requirements covered by passing tests

API-017 (order: schema, corpus, owner), API-030, API-031, API-032, API-033, API-034, API-036
(once per session across tools; ruling id and deprecated item in the key), API-070, API-095
(first line and bound of the approval screen), API-122 (corpus resolved through the registry),
PLG-313 (confirmer yes/no, pending row with `requested_by`, dry run silent, per-action gate),
CFG-113, STO-004 (`engine/` and `mcp/` import no `sqlite3`).

## Commands

- `uv run pytest -q tests/api tests/model`: 112 passed, exit 0.
- `uv run pytest -q`: 659 passed, 2 deselected, 2 xfailed, exit 0.
- `uv run ruff check` and `uv run ruff format --check` on `src/retrellysrag/engine`,
  `src/retrellysrag/mcp`, `tests/api`, `tests/support/engine_fixtures.py`,
  `tests/support/fixture_tools.py`: exit 0 each.

## What Tasks 23 and 24 call

- `Engine(catalog, settings, approvals=None, registry_factory=None)`; `engine.call(tool, params, ctx)
  -> Outcome`; `engine.registry` (lazy, `None` without a data home); `engine.config`
  (`ConfigService`); `engine.settings`; `engine.approvals`.
- `CallContext(session, "mcp" | "cli", confirmer=None)` from `retrellysrag.engine.facade`;
  `Session()` from `engine.session` (new `ses_` id and notice log per instance).
- `outcome_to_wire(outcome, session) -> (is_error, compact_json)` from `mcp.envelope`. The CLI
  `--json` output is exactly this text (PLG-906). Human mode uses `outcome.result`,
  `outcome.error` and `session.notices.admit(outcome.notices)`.
- Task 24 passes `confirmer=TerminalConfirmer` (Task 25) in `CallContext`; with none or
  `available()` false the engine records the pending approval itself (the registry, or the
  `approvals` argument) and returns `OPS_APPROVAL_NEEDS_TERMINAL` with `detail.approval_id`
  (exit 3). Task 23 passes `confirmer=None` (MCP elicitation and pending results are M1).
- Task 23 handles unknown tool names (-32602) and disabled toolsets (`API_TOOL_NOT_ENABLED`)
  before calling the engine; the engine answers an unknown tool with `API_INTERNAL_ERROR`.
- `Outcome.notices` are candidates in this order: process settings notices, configuration,
  registry, handler. `outcome_to_wire` admits them through the session log.

## Decisions inside the task

- Validation uses `validate_schema`, corpus resolution, then `check_owner_params`, as the
  Task 21 report advised (API-017 exact).
- The engine creates `ConfigService` at construction (no file read) and the registry on first
  need, so a call without corpus or approval leaves the data home untouched.
- A handler result that is not an object, holds `notices`, or does not serialise (including
  NaN) gives `API_INTERNAL_ERROR`; a paged tool's result gets `next_cursor: null` when the
  handler omitted it. The wire cuts an error message to 300 characters.
- An unexpected exception is logged at error with the tool name and exception type only (no
  message, STO-289).
- The approval screen first line is `RetrellysRAG asks for approval: <tool>[ <action>][ on <corpus>]`,
  followed by the tool's `summary`; at most 2,000 characters.
- `OPS_APPROVAL_NEEDS_TERMINAL` keeps its catalog code and message; its hint is replaced by
  "Run `retrellys approve <id>` in a terminal" (PLG-313). `OPS_APPROVAL_PENDING` was not
  added (no test needs it).
- A cursor is not signed (API-070 asks for a binding to tool and parameters only).

## Not done, by design (M1)

Pre-approval (D-054, `data.approvals.preapproved_tools`), MCP elicitation and the pending
result of API-100, same-id-while-pending (OPS-080, STO-032), per-agent views (D-057), `check_access`
rules beyond "the corpus exists" (spec 07), automatic `API_DEPRECATED` on first use of a
deprecated tool (handlers emit it; API-163 needs a ToolSpec field no M0 test requires).
