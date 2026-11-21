"""Every command's flags equal its tool's parameters (M0 plan Task 24; PLG-902)."""

from __future__ import annotations

import argparse

from retrellysrag.cli.commands import CommandSpec
from retrellysrag.cli.parser import FORBIDDEN_FLAGS, GLOBAL_FLAGS, build_parser
from retrellysrag.mcp.toolspec import ParamSpec
from tests.support.fixture_tools import FIXTURE_CATALOG, FIXTURE_COMMANDS


def _children(parser: argparse.ArgumentParser) -> dict[str, argparse.ArgumentParser]:
    for action in parser._actions:
        if isinstance(action, argparse._SubParsersAction):
            return dict(action.choices)
    return {}


def _leaf(parser: argparse.ArgumentParser, words: tuple[str, ...]) -> argparse.ArgumentParser:
    for word in words:
        parser = _children(parser)[word]
    return parser


def _walk(parser: argparse.ArgumentParser):
    yield parser
    for child in _children(parser).values():
        yield from _walk(child)


def _is_file_param(spec: ParamSpec) -> bool:
    return spec.type == "object" or (spec.type == "list" and spec.item_type == "object")


def _expected_flags(command: CommandSpec) -> set[str]:
    tool = FIXTURE_CATALOG.get(command.tool)
    assert tool is not None
    flags: set[str] = set()
    for spec in tool.params:
        if spec.name in command.positionals:
            continue
        name = "--" + spec.name.replace("_", "-")
        if _is_file_param(spec):
            flags.add(name + "-file")
        elif spec.type == "boolean":
            flags |= {name, "--no-" + name[2:]}
        else:
            flags.add(name)
    return flags


def test_parity__PLG_902() -> None:
    parser = build_parser(FIXTURE_CATALOG, FIXTURE_COMMANDS)
    for command in FIXTURE_COMMANDS:
        leaf = _leaf(parser, command.words)
        flags = {s for a in leaf._actions for s in a.option_strings if s.startswith("--")}
        positionals = [a.metavar or a.dest for a in leaf._actions if not a.option_strings]
        assert positionals == list(command.positionals)
        assert flags == _expected_flags(command) | set(GLOBAL_FLAGS) | {"--help"}, command
        # Every positional and flag is a parameter of the tool, and every parameter is one.
        tool = FIXTURE_CATALOG.get(command.tool)
        assert tool is not None
        covered = set(command.positionals) | {
            spec.name
            for spec in tool.params
            if "--" + spec.name.replace("_", "-") in flags
            or "--" + spec.name.replace("_", "-") + "-file" in flags
        }
        assert covered == {spec.name for spec in tool.params}


def test_no_forbidden_flag_anywhere__PLG_902() -> None:
    assert FORBIDDEN_FLAGS == ("yes", "assume-yes", "force-approve", "non-interactive")
    parser = build_parser(FIXTURE_CATALOG, FIXTURE_COMMANDS)
    for each in _walk(parser):
        for action in each._actions:
            for option in action.option_strings:
                bare = option.lstrip("-").removeprefix("no-")
                assert bare not in FORBIDDEN_FLAGS
