"""Run the command-line tool on the test-only tools (M0 plan Task 24).

As a script (`python -m tests.support.cli_entry <arguments>`) it calls ``main`` with the fixture
catalog and commands, the same code path as production. ``run_cli`` runs that script and
``run_main`` calls ``main`` in this process with captured streams; both give a ``CliRun``.
"""

from __future__ import annotations

import io
import os
import subprocess
import sys
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from pathlib import Path

from retrellysrag.cli.main import main
from tests.support.fixture_tools import FIXTURE_CATALOG, FIXTURE_COMMANDS

REPO_ROOT = Path(__file__).resolve().parents[2]


@dataclass(frozen=True)
class CliRun:
    code: int
    out: str
    err: str


def run_main(
    argv: Sequence[str],
    data_home: Path | None,
    *,
    env: Mapping[str, str] | None = None,
    stdin: str = "",
    **kwargs: object,
) -> CliRun:
    """Call ``main`` in this process. The environment is exactly ``env`` plus the data home."""
    full_env = dict(env or {})
    if data_home is not None:
        full_env.setdefault("RETRELLYSRAG_HOME", str(data_home))
    out, err = io.StringIO(), io.StringIO()
    code = main(
        list(argv),
        catalog=FIXTURE_CATALOG,
        commands=FIXTURE_COMMANDS,
        env=full_env,
        stdin=io.StringIO(stdin),
        stdout=out,
        stderr=err,
        **kwargs,  # type: ignore[arg-type]
    )
    return CliRun(code, out.getvalue(), err.getvalue())


def run_cli(
    argv: Sequence[str],
    data_home: Path | None,
    *,
    env: Mapping[str, str] | None = None,
    stdin: str = "",
    timeout: float = 60,
) -> CliRun:
    """Run this module in a child process with pipes (no terminal) and capture its output."""
    child_env = {
        name: value
        for name, value in os.environ.items()
        if not name.startswith(("RETRELLYSRAG_", "CLAUDE_PLUGIN_OPTION_"))
    }
    child_env["PYTHONUTF8"] = "1"
    child_env["PYTHONPATH"] = os.pathsep.join(
        part for part in (str(REPO_ROOT), child_env.get("PYTHONPATH", "")) if part
    )
    if data_home is not None:
        child_env["RETRELLYSRAG_HOME"] = str(data_home)
    child_env.update(env or {})
    done = subprocess.run(
        [sys.executable, "-m", "tests.support.cli_entry", *argv],
        input=stdin,
        capture_output=True,
        text=True,
        encoding="utf-8",
        env=child_env,
        cwd=str(REPO_ROOT),
        timeout=timeout,
        check=False,
    )
    return CliRun(done.returncode, done.stdout, done.stderr)


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:], catalog=FIXTURE_CATALOG, commands=FIXTURE_COMMANDS))
