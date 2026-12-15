"""Conformance parts placed by milestone; the CLI never reads plugin options (M0 Task 24)."""

from __future__ import annotations

import ast
import re
import sys
from collections.abc import Sequence
from pathlib import Path

import pytest

from retrellysrag.cli.commands import LOCAL_COMMANDS, PRODUCTION_COMMANDS, CommandSpec, LocalCommand
from retrellysrag.config.process import default_data_home
from tests.support import repo_parse
from tests.support.cli_entry import run_main

REPO = Path(__file__).resolve().parents[2]
CLI_SRC = REPO / "src" / "retrellysrag" / "cli"
# The M0 skeleton, the log redaction every entry point installs (SEC-082), and what
# `secrets test` runs in the CLI process (PLG-269): the secret scan, ingestion's decoder
# (ING-104) and the format table, read for a format's extensions (ING-117). This scan reads the
# CLI's own imports only: importing those two modules runs `ingest/__init__.py`, which loads
# `ingest.commit` and with it `storage` and `tiers` modules into the process; nothing is opened
# (U13-R1).
ALLOWED_PACKAGES = {"cli", "config", "engine", "mcp", "model", "storage"}
ALLOWED_MODULES = {
    "retrellysrag.security.redact",
    "retrellysrag.security.secrets",
    "retrellysrag.ingest.decode",
    "retrellysrag.ingest.formats",
}


# The command a part of PLG-905 or PLG-906 waits for (spec 11 PLG-905, PLG-906, PLG-912): part B
# of PLG-905 needs `approve` (M1), part B of PLG-906 needs `search` (code 5 and the wrapping of
# its output, M1), part C of PLG-905 needs `privacy` (M4); part A needs only the skeleton.
PART_COMMANDS = {
    ("PLG_905", "b"): "approve",
    ("PLG_906", "b"): "search",
    ("PLG_905", "c"): "privacy",
}


def _part_of(name: str) -> tuple[str, str] | None:
    """The (requirement, part) a conformance test name carries, or None."""
    part = re.search(r"part_([abc])", name)
    requirement = re.search(r"PLG_90[56]", name)
    if part is None or requirement is None:
        return None
    return requirement.group(0), part.group(1)


def placement_problems(test_names: list[str], commands: set[str]) -> list[str]:
    """Tests of a part whose command does not exist yet: a part runs when its command arrives."""
    problems = []
    for name in test_names:
        key = _part_of(name)
        needed = PART_COMMANDS.get(key) if key else None
        if key and needed and needed not in commands:
            problems.append(f"{name} checks part {key[1]} but `{needed}` is not a command")
    return problems


def command_names(commands: Sequence[CommandSpec | LocalCommand]) -> set[str]:
    """Every leading run of words of each command, tool commands and commands with no tool
    alike: `privacy set` gives `privacy` and `privacy set`."""
    return {" ".join(c.words[:i]) for c in commands for i in range(1, len(c.words) + 1)}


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
    commands = command_names((*PRODUCTION_COMMANDS, *LOCAL_COMMANDS))
    assert placement_problems(names, commands) == []
    # The check fails when a part runs before its command exists, and passes once it does.
    planted = [
        "test_x_part_b__PLG_905",
        "test_y_part_c__PLG_905",
        "test_z_part_a__PLG_905",
        "test_w_part_b__PLG_906",
    ]
    assert len(placement_problems(planted, set())) == 3
    assert placement_problems(planted, {"approve"}) == [
        "test_y_part_c__PLG_905 checks part c but `privacy` is not a command",
        "test_w_part_b__PLG_906 checks part b but `search` is not a command",
    ]
    assert placement_problems(planted, {"approve", "privacy"}) == [
        "test_w_part_b__PLG_906 checks part b but `search` is not a command"
    ]
    assert placement_problems(planted, {"approve", "privacy", "search"}) == []


def test_command_names_cover_tool_and_local_commands__PLG_912() -> None:
    """The set the placement check reads holds tool commands and commands with no tool, and
    the first words of a longer command, so `privacy set` makes `privacy` a command (U13-F6)."""

    def no_arguments(parser: object) -> None:
        return None

    def no_run(*args: object) -> int:
        return 0

    local = LocalCommand(("privacy", "set"), "title", no_arguments, no_run)
    names = command_names((CommandSpec("search", ("search",)), local))
    assert names == {"search", "privacy", "privacy set"}
    assert placement_problems(["test_y_part_c__PLG_905", "test_w_part_b__PLG_906"], names) == []
    # The production tables are read whole: `secrets test` (a command with no tool) is there.
    assert {"secrets", "secrets test"} <= command_names((*PRODUCTION_COMMANDS, *LOCAL_COMMANDS))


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
                if parts[0] == "retrellysrag" and module not in ALLOWED_MODULES:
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
