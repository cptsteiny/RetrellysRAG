"""Session fixtures for the supply-chain tests (I1 plan Task 13).

The licence scan, the lock checks and the register check each read the whole environment or
both locks. Their runs on the repository are the same on every call, so each runs once per
pytest process (one xdist worker) and the tests assert on its exit code and output. The
environment scan, which walks every installed distribution, runs once too.

A test that needs a run with another input (a planted lock, a policy in `tmp_path`, a patched
`importlib.metadata`) calls the tool itself: those runs are not the repository's.
"""

from __future__ import annotations

import contextlib
import io
import sys
from collections.abc import Callable, Sequence
from pathlib import Path
from typing import NamedTuple

import pytest

REPO = Path(__file__).resolve().parents[2]
SC_DIR = REPO / "tools" / "supply_chain"
if str(SC_DIR) not in sys.path:
    sys.path.insert(0, str(SC_DIR))

import licence_scan  # noqa: E402
import lock_checks  # noqa: E402
import register_check  # noqa: E402


class GateRun(NamedTuple):
    """The exit code and the standard output of one run of a gate's `main`."""

    code: int
    out: str


def run_main(main: Callable[[Sequence[str]], int], argv: Sequence[str] = ()) -> GateRun:
    buffer = io.StringIO()
    with contextlib.redirect_stdout(buffer):
        code = main(list(argv))
    return GateRun(code, buffer.getvalue())


@pytest.fixture(scope="session")
def licence_run() -> GateRun:
    """`licence_scan.main([])`: the installed environment and both locks."""
    return run_main(licence_scan.main)


@pytest.fixture(scope="session")
def lock_run() -> GateRun:
    """`lock_checks.main([])`: both locks, by default."""
    return run_main(lock_checks.main)


@pytest.fixture(scope="session")
def runtime_lock_run() -> GateRun:
    """`lock_checks.main` pointed at the plugin's runtime lock and its `pyproject.toml`."""
    runtime = REPO / "plugin" / "runtime"
    return run_main(
        lock_checks.main,
        ["--lock", str(runtime / "uv.lock"), "--pyproject", str(runtime / "pyproject.toml")],
    )


@pytest.fixture(scope="session")
def register_run() -> GateRun:
    """`register_check.main([])`: the register against `pyproject.toml`."""
    return run_main(register_check.main)


@pytest.fixture(scope="session")
def environment_findings() -> list[licence_scan.Finding]:
    """`licence_scan.scan_environment` of the real environment under the real policy."""
    return licence_scan.scan_environment(licence_scan.load_policy())
