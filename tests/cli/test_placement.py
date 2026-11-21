"""Conformance parts placed by milestone; the CLI never reads plugin options (M0 Task 24)."""

from __future__ import annotations

import ast
import re
import sys
from pathlib import Path

from retrellysrag.config.process import default_data_home
from tests.support.cli_entry import run_cli

REPO = Path(__file__).resolve().parents[2]
CLI_SRC = REPO / "src" / "retrellysrag" / "cli"
ALLOWED_PACKAGES = {"cli", "config", "engine", "mcp", "model", "storage"}  # the M0 skeleton


def test_conformance_parts_placed_by_milestone__PLG_912() -> None:
    names: list[str] = []
    for path in (REPO / "tests").rglob("test_*.py"):
        tree = ast.parse(path.read_text(encoding="utf-8"))
        names += [
            node.name
            for node in ast.walk(tree)
            if isinstance(node, ast.FunctionDef) and re.search(r"PLG_90[56]", node.name)
        ]
    assert any("PLG_906" in n for n in names)
    for name in names:
        # Part A only in M0: the later parts arrive with their commands (spec 11 PLG-912).
        assert "part_b" not in name and "part_c" not in name, name


def test_cli_skeleton_needs_nothing_from_a_later_milestone__PLG_912() -> None:
    for path in sorted(CLI_SRC.glob("*.py")):
        tree = ast.parse(path.read_text(encoding="utf-8"))
        for node in ast.walk(tree):
            modules: list[str] = []
            if isinstance(node, ast.Import):
                modules = [a.name for a in node.names]
            elif isinstance(node, ast.ImportFrom) and node.module and node.level == 0:
                modules = [node.module]
            for module in modules:
                parts = module.split(".")
                assert parts[0] != "sqlite3", path.name  # the CLI opens no database
                if parts[0] == "retrellysrag":
                    assert parts[1] in ALLOWED_PACKAGES, (path.name, module)


def test_cli_never_reads_plugin_options__CFG_055(data_home: Path, tmp_path: Path) -> None:
    other = tmp_path / "other home"
    # A gated call records a pending approval, so it creates `registry.db` where the data home is.
    options = {"CLAUDE_PLUGIN_OPTION_DATA_HOME": str(other), "CLAUDE_PLUGIN_OPTION_TOOLSETS": "x"}
    run = run_cli(["test", "gate", "marker"], data_home, env=options)
    assert run.code == 3, run.err
    assert (data_home / "registry.db").is_file()
    assert not other.exists()
    # With no data home given, only the default location is used (here under a fake home).
    fake_home = tmp_path / "fake home"
    fake_home.mkdir()
    env = {
        **options,
        "HOME": str(fake_home),
        "XDG_DATA_HOME": str(fake_home / "xdg"),
        "LOCALAPPDATA": str(fake_home / "local"),
        "USERPROFILE": str(fake_home),
    }
    run = run_cli(["test", "gate", "marker"], None, env=env)
    assert run.code == 3, run.err
    assert (default_data_home(sys.platform, env, fake_home) / "registry.db").is_file()
    assert not other.exists()
