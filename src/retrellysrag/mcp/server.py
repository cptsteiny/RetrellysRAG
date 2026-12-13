"""The MCP server: stdio transport, toolset filter and the two tool handlers (spec 10).

``build_server`` registers its own ``tools/list`` and ``tools/call`` handlers on the SDK's
low-level server. The SDK's validating decorators are not used: parameter validation, the
error envelope and the notice log belong to the engine (API-012 to API-018, API-032, API-036).

Three things happen here before the engine is reached:

* ``tools/list`` shows only the enabled tools (API-112);
* a tool name outside the catalog is a JSON-RPC error ``-32602`` (API-035);
* a catalog tool that is not enabled is an ``API_TOOL_NOT_ENABLED`` result (API-112).

The engine call is synchronous and runs on the event loop thread: M0 has no long-running tool,
and the registry and its connections are then used from one thread. A job-starting tool of M1
returns at once (API-080), so this stays true until a tool says otherwise.

The toolsets are fixed for the process (API-111): ``--toolsets``, else
``RETRELLYSRAG_TOOLSETS``, else ``query``, resolved by ``resolve_process_settings``.
"""

from __future__ import annotations

import argparse
import logging
import os
import sys
from collections.abc import Mapping, Sequence

import anyio
import mcp_types as types
from mcp.server.lowlevel import Server
from mcp.server.stdio import stdio_server
from mcp.shared.exceptions import MCPError

from retrellysrag import __version__
from retrellysrag.config.process import UsageError, resolve_process_settings
from retrellysrag.engine.facade import CallContext, Engine, Outcome
from retrellysrag.engine.session import Session
from retrellysrag.mcp.catalog import PRODUCTION_CATALOG
from retrellysrag.mcp.envelope import outcome_to_wire
from retrellysrag.mcp.schema import input_schema
from retrellysrag.mcp.toolspec import Catalog, ToolSpec
from retrellysrag.model.errors import make_error
from retrellysrag.security.redact import install_redaction
from retrellysrag.storage.limits import raise_open_file_limit

__all__ = ["SERVER_NAME", "build_server", "main"]

SERVER_NAME = "retrellysrag"  # API-002
EXIT_USAGE = 2
log = logging.getLogger("retrellysrag.mcp")


def _description(tool: ToolSpec) -> str:
    """The text of a tool's ``description``. M1 gives each tool its own (spec 10 section 15)."""
    return f"Tool `{tool.name}`"


def _definition(tool: ToolSpec) -> types.Tool:
    return types.Tool(
        name=tool.name, description=_description(tool), input_schema=input_schema(tool)
    )


def _result(is_error: bool, text: str) -> types.CallToolResult:
    """One compact JSON text block, no structured content (API-030)."""
    return types.CallToolResult(
        content=[types.TextContent(type="text", text=text)], is_error=is_error
    )


def build_server(engine: Engine, toolsets: frozenset[str], session: Session) -> Server:
    """The low-level server for ``engine``, listing and running only the ``toolsets`` tools."""
    catalog = engine.catalog
    enabled = {tool.name: tool for tool in catalog.enabled(toolsets)}
    context = CallContext(session, "mcp", None)  # elicitation and pending results are M1

    async def list_tools(ctx: object, params: object) -> types.ListToolsResult:
        return types.ListToolsResult(tools=[_definition(t) for t in enabled.values()])

    async def call_tool(ctx: object, params: types.CallToolRequestParams) -> types.CallToolResult:
        name = params.name
        tool = catalog.get(name)
        if tool is None:
            raise MCPError(types.INVALID_PARAMS, "Unknown tool")  # API-035
        if name not in enabled:
            error = make_error("API_TOOL_NOT_ENABLED", tool=name)
            # The toolset that enables this tool: `work` tools are not enabled by `admin` (D-072).
            error.hint = (
                f"Enable the `{tool.toolset}` toolset in the agent's server configuration, "
                "or use the CLI"
            )
            return _result(*outcome_to_wire(Outcome(False, None, error, ()), session))
        outcome = engine.call(name, params.arguments, context)
        return _result(*outcome_to_wire(outcome, session))

    return Server(
        SERVER_NAME,
        version=__version__,
        on_list_tools=list_tools,
        on_call_tool=call_tool,
    )


async def _serve(server: Server) -> None:
    async with stdio_server() as (read_stream, write_stream):
        await server.run(read_stream, write_stream, server.create_initialization_options())


class _UsageParser(argparse.ArgumentParser):
    """An argument parser whose errors are ``UsageError`` (exit 2 with ``PLG_USAGE``)."""

    def error(self, message: str) -> None:  # type: ignore[override]
        # The argparse message can hold what the host passed (a path), so it is not carried:
        # the usage line is (API-034, PLG-311; as `cli.parser.CliParser.error`).
        raise UsageError(detail={"usage": " ".join(self.format_usage().split())})

    def exit(self, status: int = 0, message: str | None = None) -> None:  # type: ignore[override]
        raise SystemExit(status)


def _parse(argv: Sequence[str]) -> dict[str, object]:
    parser = _UsageParser(prog="python -m retrellysrag.mcp", add_help=True, allow_abbrev=False)
    parser.add_argument("--toolsets", default=None, help="query, admin, work (comma separated)")
    parser.add_argument("--data-home", dest="data_home", default=None)
    return {k: v for k, v in vars(parser.parse_args(list(argv))).items() if v is not None}


def _report_usage(err: UsageError) -> int:
    """The message on standard error; nothing on standard output (API-111, PLG-263)."""
    detail = f" ({err.detail})" if err.detail else ""
    print(f"error {err.code}: {err.message}{detail}\nhint: {err.hint}", file=sys.stderr)
    return EXIT_USAGE


def setup_logging() -> None:
    """The server process's logging: every handler of the root and ``retrellysrag`` loggers,
    now and later, and ``logging.lastResort`` (standard error; standard output carries the
    protocol) redact what they write (SEC-082)."""
    for logger in (logging.getLogger(), logging.getLogger("retrellysrag")):
        install_redaction(logger)


def main(
    argv: Sequence[str] | None = None,
    *,
    catalog: Catalog = PRODUCTION_CATALOG,
    env: Mapping[str, str] | None = None,
) -> int:
    """Serve MCP on standard input and output until the host closes it. Returns the exit code."""
    raise_open_file_limit()  # STO-235, D-102 b: several open corpora need many descriptors
    try:
        args = _parse(sys.argv[1:] if argv is None else argv)
        if env is None:
            settings = resolve_process_settings(args, os.environ, role="server")
        else:
            settings = resolve_process_settings(args, env, role="server")
    except UsageError as err:
        return _report_usage(err)
    setup_logging()
    engine = Engine(catalog, settings)
    server = build_server(engine, settings.toolsets, Session())
    anyio.run(_serve, server)
    return 0
