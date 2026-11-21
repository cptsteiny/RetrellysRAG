"""``python -m retrellysrag.mcp``: the MCP server on standard input and output."""

from __future__ import annotations

import sys

from retrellysrag.mcp.server import main

if __name__ == "__main__":
    sys.exit(main())
