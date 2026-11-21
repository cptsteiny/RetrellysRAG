"""When a changed key takes effect (M0 plan Task 9; CFG-007, CFG-008, CFG-919)."""

from __future__ import annotations

from pathlib import Path

import pytest

from retrellysrag.config.registry import default_registry
from retrellysrag.config.service import ConfigService
from retrellysrag.model.notices import NoticeLog


def _svc(data_home: Path) -> ConfigService:
    return ConfigService(data_home / "config.toml", default_registry(), NoticeLog())


def test_takes_effect_points__CFG_919(data_home: Path) -> None:
    """A `job` key changed while a job runs: the running job keeps its snapshot (CFG-006)."""
    svc = _svc(data_home)
    running_job = svc.snapshot()  # a job takes one snapshot when it starts
    assert running_job.get("data.text.compression_level") == 6
    svc.write_user("data.text.compression_level", 1, actor="t")
    assert running_job.get("data.text.compression_level") == 6
    assert svc.snapshot().get("data.text.compression_level") == 1  # the next job


@pytest.mark.xfail(strict=True, reason="Task 12: needs storage.sqlite.connect")
def test_takes_effect_connection__CFG_919(data_home: Path) -> None:
    from retrellysrag.storage.sqlite import connect  # type: ignore[import-not-found]

    svc = _svc(data_home)
    db = data_home / "registry.db"
    data_home.mkdir(parents=True, exist_ok=True)
    first = connect(db, "registry", mode="write", cfg=svc.snapshot())
    before = first.execute("PRAGMA busy_timeout").fetchone()[0]
    svc.write_user("data.sqlite.busy_timeout_ms", before + 1234, actor="t")
    assert first.execute("PRAGMA busy_timeout").fetchone()[0] == before
    second = connect(db, "registry", mode="write", cfg=svc.snapshot())
    assert second.execute("PRAGMA busy_timeout").fetchone()[0] == before + 1234


@pytest.mark.xfail(strict=True, reason="Task 19: needs storage.worker.run_worker")
def test_takes_effect_restart_worker__CFG_919(data_home: Path) -> None:
    from retrellysrag.storage.worker import run_worker  # type: ignore[import-not-found]

    svc = _svc(data_home)
    seen: list[object] = []
    svc.write_user("data.worker.heartbeat_s", 7, actor="t")
    started = svc.snapshot().get("data.worker.heartbeat_s")
    # A worker loop reads data.worker.* once at its start; a later write is not used by it.
    assert run_worker is not None
    svc.write_user("data.worker.heartbeat_s", 3, actor="t")
    seen.append(started)
    assert seen == [7]
    raise AssertionError("worker loop not yet available (Task 19)")
