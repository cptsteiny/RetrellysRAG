"""The ``retrellys`` command (spec 11 section 11).

``main`` parses the command line against the tool specs, resolves the process settings, calls
the engine as actor ``cli`` and prints the outcome. It holds no tool logic: the engine validates,
gates and runs (PLG-001). The CLI ignores ``--toolsets`` and every ``CLAUDE_PLUGIN_OPTION_*``
variable (PLG-201, CFG-055): ``resolve_process_settings(role="cli")`` never reads them.

Approval is asked at a terminal by a ``TerminalConfirmer`` on this process's streams unless a
``confirmer`` is passed. Without a terminal the engine records a pending approval and answers
``OPS_APPROVAL_NEEDS_TERMINAL`` (exit 3, PLG-313); no flag or variable answers yes (SEC-197).
"""

from __future__ import annotations

import contextlib
import logging
import os
import sys
from collections.abc import Mapping, Sequence
from typing import IO

from retrellysrag.cli.commands import LOCAL_COMMANDS, PRODUCTION_COMMANDS, CommandSpec, LocalCommand
from retrellysrag.cli.output import EXIT, render_outcome, render_usage_error
from retrellysrag.cli.parser import build_parser, collect_params, global_arguments
from retrellysrag.cli.terminal import TerminalConfirmer
from retrellysrag.config.process import UsageError, resolve_process_settings
from retrellysrag.engine.approval import ApprovalStore, Confirmer
from retrellysrag.engine.facade import CallContext, Engine
from retrellysrag.engine.session import Session
from retrellysrag.mcp.catalog import PRODUCTION_CATALOG
from retrellysrag.mcp.toolspec import Catalog
from retrellysrag.security.redact import RedactFilter, install_redaction
from retrellysrag.storage import raise_open_file_limit  # STO-235

__all__ = ["EXIT", "entry", "main"]


def _wants_json(argv: Sequence[str], env: Mapping[str, str]) -> bool:
    """Whether the person asked for JSON, read from the raw arguments: used only to print a
    usage error in the form asked for, when the command line could not be parsed."""
    form = env.get("RETRELLYSRAG_FORMAT") or ""
    args = list(argv)
    for index, arg in enumerate(args):
        if arg == "--json":
            form = "json"
        elif arg == "--output" and index + 1 < len(args):
            form = args[index + 1]
        elif arg.startswith("--output="):
            form = arg.split("=", 1)[1]
    return form == "json"


@contextlib.contextmanager
def _debug_logging(stream: IO[str], enabled: bool):  # type: ignore[no-untyped-def]
    """``--debug``: the package's log records to standard error for this run."""
    if not enabled:
        yield
        return
    logger = logging.getLogger("retrellysrag")
    handler = logging.StreamHandler(stream)
    handler.setFormatter(logging.Formatter("%(levelname)s %(name)s: %(message)s"))
    handler.addFilter(RedactFilter())  # SEC-082, also when `main` runs without `entry`
    previous = logger.level
    logger.addHandler(handler)
    logger.setLevel(logging.DEBUG)
    try:
        yield
    finally:
        logger.removeHandler(handler)
        logger.setLevel(previous)


def setup_logging() -> None:
    """The ``retrellys`` process's logging: every handler of the root and ``retrellysrag``
    loggers, now and later, and ``logging.lastResort`` (which prints a warning when no handler
    is set) redact what they write (SEC-082)."""
    for logger in (logging.getLogger(), logging.getLogger("retrellysrag")):
        install_redaction(logger)


def main(
    argv: Sequence[str] | None = None,
    *,
    catalog: Catalog = PRODUCTION_CATALOG,
    commands: Sequence[CommandSpec] = PRODUCTION_COMMANDS,
    local_commands: Sequence[LocalCommand] = LOCAL_COMMANDS,
    env: Mapping[str, str] | None = None,
    stdin: IO[str] | None = None,
    stdout: IO[str] | None = None,
    stderr: IO[str] | None = None,
    confirmer: Confirmer | None = None,
    approvals: ApprovalStore | None = None,
) -> int:
    """Run one command and return its exit status (PLG-300)."""
    args_in = list(sys.argv[1:] if argv is None else argv)
    variables: Mapping[str, str] = dict(os.environ) if env is None else env
    out = stdout if stdout is not None else sys.stdout
    err = stderr if stderr is not None else sys.stderr
    inp = stdin if stdin is not None else sys.stdin

    try:
        parser = build_parser(catalog, commands, local_commands)
        try:
            with contextlib.redirect_stdout(out):  # `--help` prints here
                parsed = parser.parse_args(args_in)
        except SystemExit as stop:  # `--help`
            return int(stop.code or 0)
        settings = resolve_process_settings(global_arguments(parsed), variables, role="cli")
        if isinstance(parsed._command, LocalCommand):  # a command with no tool (section 11.3)
            with _debug_logging(err, bool(parsed.debug)):
                return parsed._command.run(parsed, settings, out, err)
        command: CommandSpec = parsed._command
        tool = catalog.get(command.tool)
        assert tool is not None  # build_parser checked it
        params = collect_params(parsed, tool, command, inp)
    except UsageError as usage:
        return render_usage_error(usage, as_json=_wants_json(args_in, variables), out=out, err=err)

    # `parsed.override_access` is accepted; the engine applies COR-304 from M1.
    with _debug_logging(err, bool(parsed.debug)):
        engine = Engine(catalog, settings, approvals=approvals)
        session = Session()
        asker = confirmer if confirmer is not None else TerminalConfirmer(inp, out, err)
        outcome = engine.call(tool.name, params, CallContext(session, "cli", asker))
    return render_outcome(
        outcome,
        session,
        as_json=settings.output == "json",
        quiet=bool(parsed.quiet),
        out=out,
        err=err,
    )


def entry() -> None:
    """The console script ``retrellys``."""
    setup_logging()
    for stream in (sys.stdout, sys.stderr):
        reconfigure = getattr(stream, "reconfigure", None)
        if reconfigure is not None:
            reconfigure(encoding="utf-8", errors="replace")  # a Windows console is not UTF-8
    raise_open_file_limit()
    try:
        code = main()
    except KeyboardInterrupt:  # no traceback: it holds install paths (PLG-311)
        code = 130  # the shell's code for an interrupt; at the approval prompt it is 3
    sys.exit(code)
