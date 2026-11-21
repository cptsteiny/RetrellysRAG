# M0 Task 23: MCP server, toolsets and the conformance harness

Status: tests pass on macOS (uv-managed Python 3.13). Not committed.

## SDK check (first step of the task)

The locked `mcp` 2.3.0 provides all three entry points the plan asks for:

1. Low-level server with replaceable handlers: `mcp.server.lowlevel.Server` (constructor `on_list_tools`
   and `on_call_tool`; `add_request_handler(method, params_type, handler)` replaces any handler except
   `initialize`).
2. Stdio transport: `mcp.server.stdio.stdio_server()` (it also points fd 1 at stderr while serving, so
   stray output cannot reach the wire).
3. In-memory pair for tests: `mcp.Client(server)` (uses `mcp.client._memory.InMemoryTransport`);
   `Client(StdioServerParameters(...))` runs a real subprocess over stdio.

## Files

Created: `src/retrellysrag/mcp/server.py`, `mcp/__main__.py`, `tests/api/test_server.py`,
`tests/api/conformance/__init__.py`, `conformance/test_harness.py`, `conformance/expected_schemas.py`,
`tests/support/mcp_client.py` (in-memory scripted client), `tests/support/mcp_entry.py` (fixture-catalog
server for subprocess runs), this report. No existing file was changed.

## Requirements covered by passing tests

API-035 (unknown tool and unknown method are JSON-RPC errors, -32602 and -32601), API-111 (bad toolset by
argument and by variable exits 2 with `PLG_USAGE` on stderr and nothing on stdout; `--toolsets
query,admin,work` starts over stdio and lists all six tools; `tools.listChanged` false), API-112 (filter;
a disabled tool returns `API_TOOL_NOT_ENABLED` naming `admin` and the CLI and never reaches the engine),
API-180 (schemas equal `expected_schemas.py`, one valid call per parameter, unknown and wrong-type codes),
API-181 (results validate against `result_schema` plus reserved fields, compact single text block, cursor
chain), API-182 (every declared code, `COR_ID_INVALID`, `COR_CORPUS_NOT_FOUND`, injected
`COR_CORPUS_READ_ONLY`, `STO_*`, `API_INTERNAL_ERROR`, `API_TOOL_NOT_ENABLED`: four MST-100 fields, catalog
`retryable`, `isError` true).

## Commands

- `uv run pytest -q tests/api`: 89 passed, exit 0.
- `uv run pytest -q --ignore=tests/cli`: 728 passed, 1 failed (`tests/config/test_process.py::test_variable_set_is_closed__CFG_050`).
  It first flagged `mcp/server.py` (a whole `os.environ` inside a conditional expression); fixed by passing
  `os.environ` straight to `resolve_process_settings`. It now flags only `cli/main.py` (Task 24's file,
  lines 83 and 101). `tests/cli` did not import yet while Task 24 was in progress.
- `uv run ruff check` and `uv run ruff format --check` on `src/retrellysrag/mcp`, `tests/api`,
  `tests/support/mcp_client.py`, `tests/support/mcp_entry.py`: exit 0 each.

## Decisions inside the task

- `main(argv=None, *, catalog=PRODUCTION_CATALOG, env=None)`: the extra keywords let `tests/support/mcp_entry.py`
  run the fixture catalog. `main` calls `raise_open_file_limit()` first (STO-235, D-102 b); `storage/limits.py`
  was present (Task 20 committed).
- argparse errors are turned into `UsageError` (message and hint on stderr, exit 2, nothing on stdout).
- Engine calls run on the event loop thread, not a worker thread: no M0 tool is long-running, and the
  registry then stays on one thread. M1's job-starting tools return at once (API-080).
- Tool `description` is a stub (`Tool \`<name>\``): `ToolSpec` has no description field; the descriptions and
  their budget are M1 (API-150 to API-152). Annotations, approval flags, `instructions`, `_meta` api version
  and `resources` (API-002, API-183) are M1 and not set.
- The test of an unknown method uses the client session's private `_dispatcher.send_raw_request`; the SDK has
  no public way to send an arbitrary method.

## Not done, by design (M1)

`initialize` result fields of API-002 beyond name and version, elicitation and pending approval results
(the server passes `confirmer=None`), toolset-dependent flags, resources.
