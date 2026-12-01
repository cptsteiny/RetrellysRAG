"""Print the data home by STO-010 and STO-011, for the launcher. Standard library only.

The launcher runs this with ``python -I`` before the package is installed, so it imports
nothing of ``retrellysrag``. It takes one optional flag, ``--hook``. Without it, it must agree
with ``retrellysrag.config.process.resolve_process_settings`` for the command-line tool, minus
the ``--data-home`` argument: the variable ``RETRELLYSRAG_HOME`` (empty counts as unset), then
the ``data.home`` redirect in the ``config.toml`` at the default location, then the platform
default. With ``--hook`` it reads ``CLAUDE_PLUGIN_OPTION_DATA_HOME`` instead of
``RETRELLYSRAG_HOME`` and no ``RETRELLYSRAG_*`` variable (CFG-056). Reading creates nothing.

A relative path (STO-344): a leading ``~`` is expanded to the user's home first. A relative
variable or redirect is ignored and the next source applies; one line on standard error names
it (``CFG_ENV_INVALID <variable>`` or ``CFG_KEY_IGNORED data.home invalid_value``), never the
value. Standard output carries only the path, which is always absolute.

Exit codes: 0 with the path and a newline on standard output; 1 when the file at the default
location cannot be read or parsed and nothing overrides it (CFG-113: the data home is unknown),
with one line on standard error.
"""

from __future__ import annotations

import os
import sys
import tomllib
from pathlib import Path, PurePosixPath

DIR_NAME = "retrellysrag"


def default_data_home() -> Path:
    """The platform default (STO-010). Local, not roaming."""
    home = Path.home()
    if sys.platform == "win32":
        local = os.environ.get("LOCALAPPDATA")
        base = Path(local) if local else home / "AppData" / "Local"
        return base / DIR_NAME
    if sys.platform == "darwin":
        return home / "Library" / "Application Support" / DIR_NAME
    xdg = os.environ.get("XDG_DATA_HOME")
    # The XDG rule: a relative path is invalid and ignored. Judged by POSIX rules.
    if xdg and PurePosixPath(xdg).is_absolute():
        return Path(xdg) / DIR_NAME
    return home / ".local" / "share" / DIR_NAME


def read_redirect(default_home: Path) -> tuple[bool, str | None]:
    """Return ``(parsed, target)`` for ``data.home`` in the default ``config.toml``."""
    try:
        raw = (default_home / "config.toml").read_bytes()
    except FileNotFoundError:
        return True, None
    except OSError:
        return False, None
    if raw.startswith(b"\xef\xbb\xbf"):
        raw = raw[3:]
    try:
        doc = tomllib.loads(raw.decode("utf-8"))
    except (UnicodeDecodeError, tomllib.TOMLDecodeError, RecursionError):
        return False, None
    section = doc.get("data")
    target = section.get("home") if isinstance(section, dict) else None
    if isinstance(target, str) and target:
        return True, target
    return True, None


def expand_home(value: str, home: Path) -> str:
    """Expand a leading ``~`` to ``home``: ``~`` alone, or ``~`` and a separator of this system."""
    if value == "~":
        return str(home)
    separators = os.sep + (os.altsep or "")
    if value[:1] == "~" and value[1:2] in separators:  # value[1:2] is not empty here
        rest = value[1:].lstrip(separators)
        return str(home / rest) if rest else str(home)
    return value


def _absolute(value: str) -> Path | None:
    path = Path(expand_home(value, Path.home()))
    return path if path.is_absolute() else None


def data_home(hook: bool = False, notices: list[str] | None = None) -> Path | None:
    """The data home, or ``None`` when it cannot be determined (CFG-113).

    ``notices`` receives one line for each source ignored as relative (STO-344).
    """
    lines = notices if notices is not None else []
    variable = "CLAUDE_PLUGIN_OPTION_DATA_HOME" if hook else "RETRELLYSRAG_HOME"
    from_variable = os.environ.get(variable)
    if from_variable:  # empty counts as unset (CFG-051)
        found = _absolute(from_variable)
        if found is not None:
            return found
        lines.append(f"CFG_ENV_INVALID {variable}")
    default_home = default_data_home()
    parsed, target = read_redirect(default_home)
    if not parsed:
        return None
    if target is not None:
        found = _absolute(target)
        if found is not None:
            return found
        lines.append("CFG_KEY_IGNORED data.home invalid_value")
    return default_home


def main(argv: list[str] | None = None) -> int:
    args = sys.argv[1:] if argv is None else argv
    unknown = [a for a in args if a != "--hook"]
    if unknown:
        sys.stderr.write("usage: _data_home.py [--hook]\n")
        return 2
    lines: list[str] = []
    found = data_home("--hook" in args, lines)
    for line in lines:
        sys.stderr.write(line + "\n")
    if found is None:
        sys.stderr.write("RetrellysRAG cannot read config.toml in its default data home.\n")
        return 1
    # Bytes, so a non-ASCII path is not changed by the console code page on Windows.
    sys.stdout.buffer.write(os.fsencode(str(found)) + b"\n")
    sys.stdout.buffer.flush()
    return 0


if __name__ == "__main__":
    sys.exit(main())
