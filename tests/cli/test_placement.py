"""Conformance parts placed by milestone; the CLI never reads plugin options (M0 Task 24)."""

from __future__ import annotations

import ast
import re
import sys
from pathlib import Path

import pytest

from retrellysrag.cli.commands import PRODUCTION_COMMANDS
from retrellysrag.config.process import default_data_home
from tests.support import repo_parse
from tests.support.cli_entry import run_main

REPO = Path(__file__).resolve().parents[2]
CLI_SRC = REPO / "src" / "retrellysrag" / "cli"
ALLOWED_PACKAGES = {"cli", "config", "engine", "mcp", "model", "storage"}  # the M0 skeleton


_PART = re.compile(r"part_([abc])")
# The part of PLG-905 and PLG-906 a command delivers: B needs `approve` (M1), C needs `privacy`
# (M4); part A needs only the skeleton (spec 11 PLG-912).
PART_COMMANDS = {"b": "approve", "c": "privacy"}


def placement_problems(test_names: list[str], commands: set[str]) -> list[str]:
    """Tests of a part whose command does not exist yet: a part runs when its command arrives."""
    problems = []
    for name in test_names:
        part = _PART.search(name)
        needed = PART_COMMANDS.get(part.group(1)) if part else None
        if needed and needed not in commands:
            problems.append(f"{name} checks part {part.group(1)} but `{needed}` is not a command")  # type: ignore[union-attr]
    return problems


def _conformance_test_names() -> list[str]:
    names: list[str] = []
    for path in repo_parse.python_files(REPO / "tests", pattern="test_*.py"):
        names += [
            node.name
            for node in ast.walk(repo_parse.parsed(path))
            if isinstance(node, ast.FunctionDef) and re.search(r"PLG_90[56]", node.name)
        ]
    return names


def test_conformance_parts_placed_by_milestone__PLG_912() -> None:
    names = _conformance_test_names()
    assert any("PLG_906" in n and "part_a" in n for n in names)  # the scan finds part A
    commands = {command.name for command in PRODUCTION_COMMANDS}
    assert placement_problems(names, commands) == []
    # The check fails when a part runs before its command exists, and passes once it does.
    planted = ["test_x_part_b__PLG_905", "test_y_part_c__PLG_906", "test_z_part_a__PLG_905"]
    assert len(placement_problems(planted, set())) == 2
    assert placement_problems(planted, {"approve"}) == [
        "test_y_part_c__PLG_906 checks part c but `privacy` is not a command"
    ]
    assert placement_problems(planted, {"approve", "privacy"}) == []


def test_cli_skeleton_needs_nothing_from_a_later_milestone__PLG_912() -> None:
    for path in repo_parse.python_files(CLI_SRC, recursive=False):
        for node in ast.walk(repo_parse.parsed(path)):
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


def test_cli_never_reads_plugin_options__CFG_055(
    data_home: Path, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    other = tmp_path / "other home"
    # A gated call records a pending approval, so it creates `registry.db` where the data home is.
    options = {"CLAUDE_PLUGIN_OPTION_DATA_HOME": str(other), "CLAUDE_PLUGIN_OPTION_TOOLSETS": "x"}
    run = run_main(["test", "gate", "marker"], data_home, env=options)
    assert run.code == 3, run.err
    assert (data_home / "registry.db").is_file()
    assert not other.exists()
    # With no data home given, only the default location is used (here under a fake home).
    fake_home = tmp_path / "fake home"
    fake_home.mkdir()
    # The process default is derived from the user's home directory, which `Path.home()` reads from
    # the process environment (restored after the test).
    monkeypatch.setenv("HOME", str(fake_home))
    monkeypatch.setenv("USERPROFILE", str(fake_home))
    env = {
        **options,
        "HOME": str(fake_home),
        "XDG_DATA_HOME": str(fake_home / "xdg"),
        "LOCALAPPDATA": str(fake_home / "local"),
        "USERPROFILE": str(fake_home),
    }
    run = run_main(["test", "gate", "marker"], None, env=env)
    assert run.code == 3, run.err
    assert (default_data_home(sys.platform, env, fake_home) / "registry.db").is_file()
    assert not other.exists()
