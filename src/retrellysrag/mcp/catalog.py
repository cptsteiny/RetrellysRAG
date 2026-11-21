"""The production tool catalog. Empty in M0: the first real tools arrive in M1."""

from __future__ import annotations

from retrellysrag.mcp.toolspec import Catalog

__all__ = ["PRODUCTION_CATALOG"]

PRODUCTION_CATALOG: Catalog = Catalog(())
