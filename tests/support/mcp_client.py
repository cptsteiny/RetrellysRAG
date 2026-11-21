"""A scripted MCP client over the SDK's in-memory pair (M0 plan Task 23).

``scripted`` builds the server for an engine, connects a client to it in this process and runs
one coroutine; the test stays synchronous. ``call`` returns the wire pieces of one tool call.
"""

from __future__ import annotations

import asyncio
import json
from collections.abc import Awaitable, Callable, Iterable

from mcp import Client

from retrellysrag.engine.facade import Engine
from retrellysrag.engine.session import Session
from retrellysrag.mcp.server import build_server


def scripted[T](
    engine: Engine,
    toolsets: Iterable[str],
    script: Callable[[Client], Awaitable[T]],
    *,
    session: Session | None = None,
) -> T:
    """Run ``script(client)`` against a server built over ``engine`` with ``toolsets``."""

    async def main() -> T:
        server = build_server(engine, frozenset(toolsets), session or Session())
        async with Client(server) as client:
            return await script(client)

    return asyncio.run(main())


async def call(client: Client, tool: str, arguments: dict | None = None) -> tuple[bool, dict, str]:
    """``(isError, parsed object, text)`` of one call; asserts exactly one text block."""
    result = await client.call_tool(tool, arguments)
    assert len(result.content) == 1 and result.content[0].type == "text"
    text = result.content[0].text
    return bool(result.is_error), json.loads(text), text
