"""Run the MCP server with the fixture catalog: ``python -m tests.support.mcp_entry <args>``.

The production catalog is empty in M0, so a subprocess test of the server that needs tools
starts it here (M0 plan Task 23). Everything else is the production ``main``.
"""

from __future__ import annotations

import sys

from retrellysrag.mcp.server import main
from tests.support.fixture_tools import FIXTURE_CATALOG

if __name__ == "__main__":
    sys.exit(main(sys.argv[1:], catalog=FIXTURE_CATALOG))
