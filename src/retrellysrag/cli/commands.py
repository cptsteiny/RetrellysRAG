"""The command table of the command-line tool (spec 11 sections 11.2 and 11.3).

Each ``CommandSpec`` ties a command (the words typed) to one catalog tool and names the tool
parameters that are positionals, in order. Every other parameter is a flag (PLG-202). The
production table is empty in M0 (the first real tools arrive in M1); tests pass the table of
the test-only tools in ``tests/support/fixture_tools.py``.

Each ``LocalCommand`` is a command with no tool (section 11.3): it adds its own arguments to
its parser and runs in the CLI process, without the engine. ``LOCAL_COMMANDS`` lists them; they
do not depend on the catalog, so every command line has them.
"""

from __future__ import annotations

import argparse
from collections.abc import Callable
from dataclasses import dataclass
from typing import IO

from retrellysrag.cli import secrets
from retrellysrag.config.process import ProcessSettings

__all__ = ["LOCAL_COMMANDS", "PRODUCTION_COMMANDS", "CommandSpec", "LocalCommand"]


@dataclass(frozen=True)
class CommandSpec:
    tool: str
    words: tuple[str, ...]
    positionals: tuple[str, ...] = ()


@dataclass(frozen=True)
class LocalCommand:
    """A command with no tool. ``title`` is the first line of its help (PLG-325); ``run``
    returns the exit status (PLG-300) and raises ``UsageError`` for a usage fault (exit 2)."""

    words: tuple[str, ...]
    title: str
    configure: Callable[[argparse.ArgumentParser], None]
    run: Callable[[argparse.Namespace, ProcessSettings, IO[str], IO[str]], int]


PRODUCTION_COMMANDS: tuple[CommandSpec, ...] = ()

LOCAL_COMMANDS: tuple[LocalCommand, ...] = (
    LocalCommand(secrets.WORDS, secrets.TITLE, secrets.configure, secrets.run),
)
