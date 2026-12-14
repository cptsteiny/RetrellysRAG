"""The command-line parser, generated from the tool specs (spec 11 sections 11.1 and 11.2).

``build_parser`` makes one ``argparse`` parser for a catalog and a command table. A command is a
chain of words (``test echo``). Its positionals are the tool parameters the table names; every
other parameter is a flag with the parameter's name, hyphens for underscores (PLG-202):

* a boolean is ``--x`` and ``--no-x``;
* a list is the flag repeated, or one comma-separated value;
* an object, or a list of objects, takes ``--<name>-file <path>`` (``-`` reads standard input);
* an enum is not limited to its values here, and a number that does not parse is passed on as
  text: the engine checks values and types and answers ``API_INVALID_PARAMETER`` (PLG-204).

A flag that is absent is not sent (PLG-203): every parameter default is ``argparse.SUPPRESS``.
The parser checks the command line only. Its faults, a malformed JSON file included, raise
``UsageError`` (exit 2, ``PLG_USAGE``) and never reach the engine (PLG-204).

The global flags of section 11.1 are accepted before and after the command words. A command
with no tool (``LocalCommand``, section 11.3) adds its own arguments; its leaf's ``_command`` is
the ``LocalCommand``.
"""

from __future__ import annotations

import argparse
import json
from collections.abc import Sequence
from typing import IO, Any

from retrellysrag.cli.commands import LOCAL_COMMANDS, CommandSpec, LocalCommand
from retrellysrag.config.process import UsageError
from retrellysrag.mcp.toolspec import Catalog, ParamSpec, ToolSpec

__all__ = [
    "FORBIDDEN_FLAGS",
    "GLOBAL_FLAGS",
    "build_parser",
    "collect_params",
    "global_arguments",
]

GLOBAL_FLAGS: tuple[str, ...] = (
    "--data-home",
    "--profile",
    "--project-dir",
    "--offline",
    "--output",
    "--json",
    "--override-access",
    "--no-color",
    "--quiet",
    "--debug",
)
FORBIDDEN_FLAGS: tuple[str, ...] = ("yes", "assume-yes", "force-approve", "non-interactive")

_FLAG_PREFIX = "p_"  # namespace attribute of a tool parameter
_FILE_PREFIX = "pf_"  # namespace attribute of the `--<name>-file` of an object parameter
_SUPPRESS = argparse.SUPPRESS


class CliParser(argparse.ArgumentParser):
    """An ``ArgumentParser`` whose faults are ``UsageError`` and whose help starts with a title
    line naming the tool or the owner requirement (PLG-325)."""

    title_line: str = ""

    def error(self, message: str) -> Any:
        # The argparse message can hold what the person typed (a query, a path), so it is not
        # carried: the usage line is.
        raise UsageError(detail={"usage": " ".join(self.format_usage().split())})

    def format_help(self) -> str:
        text = super().format_help()
        return f"{self.title_line}\n\n{text}" if self.title_line else text


def _add_globals(parser: CliParser, *, root: bool) -> None:
    """Add the global flags. Only the root parser has defaults, so a flag given before the
    command is not overwritten by the absent flag after it."""

    def default(value: object = None) -> object:
        return value if root else _SUPPRESS

    parser.add_argument(
        "--data-home", metavar="DIR", default=default(), help="the data home (RETRELLYSRAG_HOME)"
    )
    parser.add_argument(
        "--profile", metavar="NAME", default=default(), help="the profile (RETRELLYSRAG_PROFILE)"
    )
    parser.add_argument(
        "--project-dir",
        metavar="DIR",
        default=default(),
        help="the project directory (RETRELLYSRAG_PROJECT_DIR)",
    )
    parser.add_argument(
        "--offline",
        action="store_true",
        default=default(),
        help="refuse network access (RETRELLYSRAG_OFFLINE=1)",
    )
    parser.add_argument(
        "--output",
        metavar="human|json",
        default=default(),
        help="output form (RETRELLYSRAG_FORMAT)",
    )
    parser.add_argument(
        "--json",
        dest="output",
        action="store_const",
        const="json",
        default=default(),
        help="same as --output json",
    )
    parser.add_argument(
        "--override-access",
        action="store_true",
        default=default(),
        help="lift read_only for this call (audited)",
    )
    parser.add_argument(
        "--no-color", action="store_true", default=default(), help="no colour (NO_COLOR)"
    )
    parser.add_argument("--quiet", action="store_true", default=default(), help="print no notices")
    parser.add_argument(
        "--debug", action="store_true", default=default(), help="log to standard error"
    )


def global_arguments(args: argparse.Namespace) -> dict[str, object]:
    """The arguments ``resolve_process_settings`` takes, from a parsed command line."""
    return {
        "data_home": args.data_home,
        "profile": args.profile,
        "project_dir": args.project_dir,
        "offline": True if args.offline else None,
        "output": args.output,
    }


def _flag_name(name: str) -> str:
    return name.replace("_", "-")


def _is_file_param(spec: ParamSpec) -> bool:
    return spec.type == "object" or (spec.type == "list" and spec.item_type == "object")


def _convert(kind: str | None, raw: str) -> object:
    """A number from its text, else the text itself: the engine rejects a wrong type."""
    try:
        if kind == "integer":
            return int(raw)
        if kind == "number":
            return float(raw)
    except ValueError:
        pass
    return raw


def _help(spec: ParamSpec) -> str:
    text = f"{spec.type} parameter `{spec.name}`"
    if spec.type == "enum" and spec.enum:
        text += " (one of " + ", ".join(spec.enum) + ")"
    return text.replace("%", "%%")


def _add_positional(parser: CliParser, spec: ParamSpec) -> None:
    dest = _FLAG_PREFIX + spec.name
    required = spec.required == "yes"  # a conditional positional is optional here (PLG-204)
    if spec.type == "list":
        parser.add_argument(
            dest,
            metavar=spec.name,
            nargs="+" if required else "*",
            default=_SUPPRESS,
            help=_help(spec),
        )
    else:
        parser.add_argument(
            dest,
            metavar=spec.name,
            nargs=None if required else "?",
            default=_SUPPRESS,
            help=_help(spec),
        )


def _add_flag(parser: CliParser, spec: ParamSpec) -> None:
    flag = "--" + _flag_name(spec.name)
    if _is_file_param(spec):
        parser.add_argument(
            flag + "-file",
            dest=_FILE_PREFIX + spec.name,
            metavar="PATH",
            default=_SUPPRESS,
            help=f"JSON file for `{spec.name}` ('-' reads standard input)",
        )
    elif spec.type == "boolean":
        parser.add_argument(
            flag,
            dest=_FLAG_PREFIX + spec.name,
            action=argparse.BooleanOptionalAction,
            default=_SUPPRESS,
            help=_help(spec),
        )
    elif spec.type == "list":
        parser.add_argument(
            flag,
            dest=_FLAG_PREFIX + spec.name,
            action="append",
            metavar=spec.name.upper(),
            default=_SUPPRESS,
            help=_help(spec) + "; repeat the flag or give a comma-separated value",
        )
    else:
        parser.add_argument(
            flag,
            dest=_FLAG_PREFIX + spec.name,
            metavar=spec.name.upper(),
            default=_SUPPRESS,
            help=_help(spec),
        )


def _new_parser(*, title: str, prog: str) -> CliParser:
    parser = CliParser(prog=prog, allow_abbrev=False, add_help=True)
    parser.title_line = title
    return parser


def build_parser(
    catalog: Catalog,
    commands: Sequence[CommandSpec],
    local_commands: Sequence[LocalCommand] = LOCAL_COMMANDS,
) -> CliParser:
    """The parser of ``retrellys`` for these commands. Each command's tool must be in the
    catalog and each positional a parameter of that tool (``ValueError`` otherwise)."""
    root = _new_parser(
        title="RetrellysRAG command-line tool (spec 11 section 11)", prog="retrellys"
    )
    _add_globals(root, root=True)
    groups: dict[tuple[str, ...], argparse._SubParsersAction] = {}
    root_actions = root.add_subparsers(dest="_word0", metavar="<command>", required=True)
    groups[()] = root_actions
    leaves: set[tuple[str, ...]] = set()

    def group(path: tuple[str, ...]) -> argparse._SubParsersAction:
        if path in groups:
            return groups[path]
        parent = group(path[:-1])
        if path in leaves:
            raise ValueError(f"command {' '.join(path)!r} is both a command and a group")
        sub = parent.add_parser(
            path[-1], help=f"commands under `{' '.join(path)}`", allow_abbrev=False
        )
        sub.title_line = f"Commands under `{' '.join(path)}`"  # type: ignore[attr-defined]
        _add_globals(sub, root=False)
        groups[path] = sub.add_subparsers(
            dest=f"_word{len(path)}", metavar="<command>", required=True
        )
        return groups[path]

    for command in commands:
        tool = catalog.get(command.tool)
        if tool is None:
            raise ValueError(f"command {' '.join(command.words)!r} names unknown tool")
        names = {p.name for p in tool.params}
        if not set(command.positionals) <= names:
            raise ValueError(f"command {' '.join(command.words)!r} has an unknown positional")
        if command.words in leaves or command.words in groups:
            raise ValueError(f"duplicate command {' '.join(command.words)!r}")
        leaves.add(command.words)
        parent = group(command.words[:-1])
        leaf = parent.add_parser(command.words[-1], help=f"tool `{tool.name}`", allow_abbrev=False)
        # The test tools have no spec 10 section 12 block; a production tool has one (PLG-325).
        suffix = "" if command.words[0] == "test" else " (spec 10 section 12)"
        leaf.title_line = f"Tool `{tool.name}`{suffix}"  # type: ignore[attr-defined]
        _add_globals(leaf, root=False)
        specs = {p.name: p for p in tool.params}
        for name in command.positionals:
            _add_positional(leaf, specs[name])
        for spec in tool.params:
            if spec.name not in command.positionals:
                _add_flag(leaf, spec)
        leaf.set_defaults(_command=command)
    for local in local_commands:
        if local.words in leaves or local.words in groups:
            raise ValueError(f"duplicate command {' '.join(local.words)!r}")
        leaves.add(local.words)
        parent = group(local.words[:-1])
        leaf = parent.add_parser(local.words[-1], help=local.title, allow_abbrev=False)
        leaf.title_line = local.title  # type: ignore[attr-defined]
        _add_globals(leaf, root=False)
        local.configure(leaf)
        leaf.set_defaults(_command=local)
    return root


def _read_json_file(path: str, stdin: IO[Any]) -> object:
    """The JSON value of a file or, for ``-``, of standard input. Anything else than UTF-8 JSON,
    and an empty file, is a usage error (Review Focus 3)."""
    fault = UsageError(detail={"reason": "the JSON file is unreadable, empty or not UTF-8 JSON"})
    try:
        if path == "-":
            raw = stdin.buffer.read() if hasattr(stdin, "buffer") else stdin.read()
        else:
            with open(path, "rb") as handle:
                raw = handle.read()
        text = raw.decode("utf-8-sig") if isinstance(raw, bytes) else raw.removeprefix("﻿")
    except (OSError, UnicodeDecodeError, ValueError) as exc:
        raise fault from exc
    if not text.strip():
        raise fault
    try:
        return json.loads(text)
    except ValueError as exc:
        raise fault from exc


def collect_params(
    args: argparse.Namespace, tool: ToolSpec, command: CommandSpec, stdin: IO[Any]
) -> dict[str, object]:
    """The parameters the person gave, by name; an absent flag is absent (PLG-203)."""
    values = vars(args)
    params: dict[str, object] = {}
    for spec in tool.params:
        file_key = _FILE_PREFIX + spec.name
        key = _FLAG_PREFIX + spec.name
        if file_key in values:
            params[spec.name] = _read_json_file(values[file_key], stdin)
        elif key in values:
            raw = values[key]
            if spec.type == "list":
                parts = [raw] if isinstance(raw, str) else list(raw)
                items = [p for part in parts for p in part.split(",") if p != ""]
                params[spec.name] = [_convert(spec.item_type, item) for item in items]
            elif isinstance(raw, str):
                params[spec.name] = _convert(spec.type, raw)
            else:
                params[spec.name] = raw
    return params
