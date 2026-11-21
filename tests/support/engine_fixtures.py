"""Shared pieces of the engine, envelope and cursor tests (M0 plan Task 22)."""

from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path

from retrellysrag.engine.facade import CallContext, Engine
from retrellysrag.engine.session import Session
from retrellysrag.mcp.toolspec import Catalog
from tests.support.fixture_tools import FIXTURE_CATALOG
from tests.support.store_fixtures import settings_for

# One valid call for each fixture tool.
VALID_PARAMS: dict[str, dict] = {
    "t_echo": {"text": "x", "left": "l"},
    "t_page": {},
    "t_act": {"action": "get"},
    "t_gate": {"target": "x", "dry_run": True},
    "t_fail": {"code": "STO_DB_BUSY"},
    "t_work": {},
}


@dataclass
class FakeConfirmer:
    """A `Confirmer` that answers as told and records the screens it was shown."""

    answer: bool = True
    is_available: bool = True
    screens: list[str] = field(default_factory=list)

    def available(self) -> bool:
        return self.is_available

    def confirm(self, screen: str) -> bool:
        self.screens.append(screen)
        return self.answer


def make_engine(data_home: Path, catalog: Catalog = FIXTURE_CATALOG, **kwargs: object) -> Engine:
    return Engine(catalog, settings_for(data_home), **kwargs)  # type: ignore[arg-type]


def cli_ctx(session: Session | None = None, confirmer: object = None) -> CallContext:
    return CallContext(session or Session(), "cli", confirmer)  # type: ignore[arg-type]
