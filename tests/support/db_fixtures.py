"""Shared pieces of the SQLite and migration tests (M0 plan Task 12)."""

from __future__ import annotations

import shutil
from pathlib import Path

from retrellysrag.config.registry import default_registry
from retrellysrag.config.resolver import ConfigSnapshot
from retrellysrag.config.service import ConfigService
from retrellysrag.model.notices import NoticeLog

FIXTURES = Path(__file__).resolve().parents[1] / "storage" / "fixtures"


def config_service(data_home: Path) -> ConfigService:
    data_home.mkdir(parents=True, exist_ok=True)
    return ConfigService(data_home / "config.toml", default_registry(), NoticeLog())


def snapshot(data_home: Path, **overrides: object) -> ConfigSnapshot:
    """A snapshot with user values; keys are given with `__` for `.` (`data__sqlite__x`)."""
    svc = config_service(data_home)
    for key, value in overrides.items():
        svc.write_user(key.replace("__", "."), value, actor="test")
    return svc.snapshot()


def scripts(tmp_path: Path, fixture: str, *names: str) -> Path:
    """A fresh directory with a copy of `names` (all files when none) from a fixture set."""
    target = tmp_path / f"scripts-{fixture}-{len(names)}"
    target.mkdir(parents=True, exist_ok=True)
    source = FIXTURES / fixture
    for item in sorted(source.glob("*.sql")):
        if not names or item.name in names or item.name[:4] in names:
            shutil.copyfile(item, target / item.name)
    return target
