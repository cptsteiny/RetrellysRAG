"""Approval at an interactive terminal (PLG-313, SEC-197, D-054, D-055).

``TerminalConfirmer`` is the command line's ``Confirmer``: the engine asks ``available()`` first
and, when it is true, shows the screen and reads one answer from the terminal device. Nothing
answers yes for a person: there is no flag, variable or file that does (SEC-197). Only the answer
``y`` or ``yes`` in any case approves; anything else, an empty line, end of input and Ctrl-C
decline.

The screen and the prompt go to the terminal device the answer is read from, so the person who
answers sees what they approve and standard output keeps only the result (PLG-310, SEC-194).
When no device opens, the answer is read from standard input and the screen and the prompt go
to standard error, never to standard output, and only when standard error is the same terminal
as standard input. Otherwise the person could answer a screen they never saw, so the confirmer
is not available and the engine records a pending approval (SEC-194, PLG-313).
"""

from __future__ import annotations

import os
import sys
from collections.abc import Mapping
from contextlib import suppress
from typing import IO

from retrellysrag.engine import approval as _approval
from retrellysrag.mcp.toolspec import ToolSpec

__all__ = ["PROMPT", "TerminalConfirmer", "approval_screen"]

PROMPT = "Approve? [y/N] "
_YES = frozenset({"y", "yes"})
_WINDOWS = sys.platform == "win32"


def _is_console(fd: int) -> bool:
    """Windows: whether ``fd`` is a console. The C runtime's ``isatty`` is true for any
    character device, ``NUL`` included; ``GetConsoleMode`` succeeds only on a console."""
    import ctypes
    import msvcrt

    try:
        handle = msvcrt.get_osfhandle(fd)  # type: ignore[attr-defined]
        mode = ctypes.c_ulong()
        kernel32 = ctypes.windll.kernel32  # type: ignore[attr-defined]
        return bool(kernel32.GetConsoleMode(ctypes.c_void_p(handle), ctypes.byref(mode)))
    except (OSError, ValueError, AttributeError):
        return False


def _is_tty(stream: object) -> bool:
    isatty = getattr(stream, "isatty", None)
    if isatty is None:
        return False
    try:
        if not isatty():
            return False
    except (OSError, ValueError):  # a closed stream
        return False
    if not _WINDOWS:
        return True
    try:
        fd = stream.fileno()  # type: ignore[attr-defined]
    except (AttributeError, OSError, ValueError):  # no descriptor: its own answer stands
        return True
    return _is_console(fd)


def _same_terminal(a: object, b: object) -> bool:
    """Whether two terminal streams are the same terminal. Windows: a process has one console.
    A stream with no descriptor is trusted on its own ``isatty`` answer, as in ``_is_tty``."""
    if _WINDOWS:
        return True
    try:
        fa, fb = a.fileno(), b.fileno()  # type: ignore[attr-defined]
    except (AttributeError, OSError, ValueError):
        return True
    try:
        return os.path.samestat(os.fstat(fa), os.fstat(fb))
    except OSError:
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

    def __init__(self, stdin: IO[str], stdout: IO[str], stderr: IO[str] | None = None) -> None:
        self._stdin = stdin
        self._stdout = stdout
        self._stderr = stderr

    def _fallback_writer(self) -> IO[str] | None:
        """Where the screen goes when no device opens: standard error, only when it is the
        terminal the answer is read from (SEC-194); otherwise None."""
        writer = self._stderr if self._stderr is not None else sys.stderr
        if _is_tty(writer) and _same_terminal(self._stdin, writer):
            return writer
        return None

    def available(self) -> bool:
        """True only when input and output are a terminal and the screen can be shown on the
        terminal the answer comes from: a terminal device opens, or standard error is the same
        terminal as standard input."""
        if not (_is_tty(self._stdin) and _is_tty(self._stdout)):
            return False
        device = _open_device()
        if device is not None:
            for stream in device:
                with suppress(OSError):
                    stream.close()
            return True
        return self._fallback_writer() is not None

    def confirm(self, screen: str) -> bool:
        """Show the screen and ask on the terminal device; True only for ``y`` or ``yes``.

        Ctrl-C and end of input at the prompt decline (PLG-300 exit 3, not a traceback)."""
        device = _open_device()
        if device is None:  # no controlling terminal: standard input, and standard error
            fallback = self._fallback_writer()
            if fallback is None:  # the screen could not be seen where the answer is typed
                return False
            reader, writer = self._stdin, fallback
        else:
            reader, writer = device
        answer = ""
        try:
            try:
                writer.write(screen + "\n" + PROMPT)
                writer.flush()
                answer = reader.readline()
            except (OSError, UnicodeDecodeError, ValueError, EOFError, KeyboardInterrupt):
                answer = ""
            with suppress(OSError, ValueError):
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
