"""The command table of the command-line tool (spec 11 section 11.2).

Each ``CommandSpec`` ties a command (the words typed) to one catalog tool and names the tool
parameters that are positionals, in order. Every other parameter is a flag (PLG-202). The
production table is empty in M0 (the first real tools arrive in M1); tests pass the table of
the test-only tools in ``tests/support/fixture_tools.py``.
"""

from __future__ import annotations

from dataclasses import dataclass

__all__ = ["PRODUCTION_COMMANDS", "CommandSpec"]


@dataclass(frozen=True)
class CommandSpec:
    tool: str
    words: tuple[str, ...]
    positionals: tuple[str, ...] = ()


PRODUCTION_COMMANDS: tuple[CommandSpec, ...] = ()
