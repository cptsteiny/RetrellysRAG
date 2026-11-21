"""Approval at an interactive terminal (PLG-313, SEC-197, D-054, D-055).

``TerminalConfirmer`` is the command line's ``Confirmer``: the engine asks ``available()`` first
and, when it is true, shows the screen and reads one answer from the terminal device. Nothing
answers yes for a person: there is no flag, variable or file that does (SEC-197). Only the answer
``y`` or ``yes`` in any case approves; anything else, an empty line and end of input decline.
"""

from __future__ import annotations

import os
from collections.abc import Mapping
from contextlib import suppress
from typing import IO

from retrellysrag.engine import approval as _approval
from retrellysrag.mcp.toolspec import ToolSpec

__all__ = ["PROMPT", "TerminalConfirmer", "approval_screen"]

PROMPT = "Approve? [y/N] "
_YES = frozenset({"y", "yes"})


def _is_tty(stream: object) -> bool:
    isatty = getattr(stream, "isatty", None)
    if isatty is None:
        return False
    try:
        return bool(isatty())
    except (OSError, ValueError):  # a closed stream
        return False


def _open_device() -> tuple[IO[str], IO[str]] | None:
    """The terminal device for reading and writing, or None when the process has none."""
    reader_name, writer_name = ("CONIN$", "CONOUT$") if os.name == "nt" else ("/dev/tty",) * 2
    try:
        reader = open(reader_name, encoding="utf-8", errors="replace")  # noqa: SIM115
    except OSError:
        return None
    try:
        writer = open(writer_name, "w", encoding="utf-8", errors="replace")  # noqa: SIM115
    except OSError:
        reader.close()
        return None
    return reader, writer


class TerminalConfirmer:
    """Asks the person at the terminal; implements ``engine.approval.Confirmer``."""

    def __init__(self, stdin: IO[str], stdout: IO[str]) -> None:
        self._stdin = stdin
        self._stdout = stdout

    def available(self) -> bool:
        """True only when both input and output are a terminal."""
        return _is_tty(self._stdin) and _is_tty(self._stdout)

    def confirm(self, screen: str) -> bool:
        """Print the screen, ask on the terminal device, and return True for ``y`` or ``yes``."""
        self._stdout.write(screen + "\n")
        self._stdout.flush()
        device = _open_device()
        if device is None:  # no controlling terminal; both streams were checked to be one
            reader, writer = self._stdin, self._stdout
        else:
            reader, writer = device
        try:
            writer.write(PROMPT)
            writer.flush()
            try:
                answer = reader.readline()
            except (OSError, UnicodeDecodeError, ValueError):
                answer = ""
            writer.write("\n" if not answer.endswith("\n") else "")
            writer.flush()
        finally:
            if device is not None:
                for stream in device:
                    with suppress(OSError):
                        stream.close()
        return answer.strip().lower() in _YES


def approval_screen(tool: ToolSpec, params: Mapping[str, object], corpus: str | None = None) -> str:
    """The screen of API-095: the engine's text, with ``corpus`` named when the call lacks one."""
    screen, _summary = _approval.approval_screen(tool, params)
    first, _, rest = screen.partition("\n")
    if corpus is not None and " on " not in first:
        first = f"{first} on {corpus}"
    return (first + "\n" + rest)[: _approval.SCREEN_MAX_CHARS]
