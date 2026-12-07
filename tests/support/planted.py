"""Planted pytest projects for the tests of the suite configuration (I1 Task 7).

A planted project copies the real top-level modules of `tests/` (`conftest.py` and the
`-p` plugin that registers the run options) and the real `[tool.pytest.ini_options]` section
of `pyproject.toml` into a temporary directory, beside a `docs/` directory as in the real
tree, so a nested pytest run there behaves like the real tree: the suite table, `--suite`,
`--serial`, the worker cap, the RDM-102 skip guard, the process-marker guard and the JUnit
properties all come from the real files.
"""

from __future__ import annotations

import os
import re
import shutil
import subprocess
import sys
import textwrap
from dataclasses import dataclass
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[2]

# Variables an outer xdist worker or pytest run sets; a nested run must not inherit them, or a
# nested test would see the outer worker's identity.
_OUTER_ENV = (
    "PYTEST_ADDOPTS",
    "PYTEST_CURRENT_TEST",
    "PYTEST_XDIST_AUTO_NUM_WORKERS",
    "PYTEST_XDIST_TESTRUNUID",
    "PYTEST_XDIST_WORKER",
    "PYTEST_XDIST_WORKER_COUNT",
)


def ini_section() -> str:
    """The real `[tool.pytest.ini_options]` section, verbatim."""
    text = (REPO_ROOT / "pyproject.toml").read_text(encoding="utf-8")
    start = text.index("[tool.pytest.ini_options]")
    end = text.find("\n[", start + 1)
    return text[start:] if end == -1 else text[start : end + 1]


def plant(root: Path, files: dict[str, str]) -> Path:
    """Make a project at `root` with the real top-level test modules and ini section, a
    `docs/` directory, plus `files`.

    The `docs/` directory matters: pytest takes the value of an option it does not know yet
    for a path, and `docs` names a directory at the real root (U2-F1). Each key of `files` is
    a path relative to `root`; each value is dedented before it is written.
    """
    tests = root / "tests"
    tests.mkdir(parents=True)
    for module in sorted((REPO_ROOT / "tests").glob("*.py")):
        if not module.name.startswith("test_"):
            shutil.copyfile(module, tests / module.name)
    (root / "docs").mkdir()
    (root / "docs" / "README.md").write_text("Planted documents.\n", encoding="utf-8")
    (root / "pyproject.toml").write_text(ini_section(), encoding="utf-8")
    for rel, body in files.items():
        path = root / rel
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(textwrap.dedent(body), encoding="utf-8")
    return root


def support_files() -> dict[str, str]:
    """The real helper modules of `tests/support` (not its tests), for a planted test that
    needs them, for example `store_fixtures.make_registry`."""
    support = REPO_ROOT / "tests" / "support"
    return {
        f"tests/support/{path.name}": path.read_text(encoding="utf-8")
        for path in sorted(support.glob("*.py"))
        if not path.name.startswith("test_")
    }


@dataclass(frozen=True)
class Run:
    code: int
    out: str

    def lines_with(self, prefix: str) -> list[str]:
        """The text after `prefix` of each output line that starts with it."""
        return [
            line[len(prefix) :].strip() for line in self.out.splitlines() if line.startswith(prefix)
        ]

    def passed(self) -> list[str]:
        """Node IDs reported `PASSED` by `-rA`, in order, duplicates kept."""
        return self.lines_with("PASSED ")

    def collected(self) -> list[str]:
        """Node IDs listed by `--collect-only -q`, in order, duplicates kept."""
        return [line.strip() for line in self.out.splitlines() if re.match(r"^\S+::\S", line)]


def run_pytest(
    root: Path, *args: str, env: dict[str, str] | None = None, timeout: float = 300
) -> Run:
    """Run pytest in `root` with `args`, outside any outer worker's environment."""
    child_env = {k: v for k, v in os.environ.items() if k not in _OUTER_ENV}
    child_env["PYTHONUTF8"] = "1"
    if env:
        child_env.update(env)
    proc = subprocess.run(
        [sys.executable, "-m", "pytest", *args, "-p", "no:cacheprovider"],
        cwd=root,
        capture_output=True,
        text=True,
        encoding="utf-8",
        env=child_env,
        timeout=timeout,
        check=False,
    )
    return Run(proc.returncode, proc.stdout + proc.stderr)
