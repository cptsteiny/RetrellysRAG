"""Print the data home by STO-010 and STO-011, for the launcher. Standard library only.

The launcher runs this with ``python -I`` before the package is installed, so it imports
nothing of ``retrellysrag``. It takes no argument. It must agree with
``retrellysrag.config.process.resolve_process_settings`` for the command-line tool, minus
the ``--data-home`` argument: the variable ``RETRELLYSRAG_HOME`` (empty counts as unset), then
the ``data.home`` redirect in the ``config.toml`` at the default location, then the platform
default. Reading creates nothing.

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


def data_home() -> Path | None:
    """The data home, or ``None`` when it cannot be determined (CFG-113)."""
    from_variable = os.environ.get("RETRELLYSRAG_HOME")
    if from_variable:
        return Path(from_variable)
    default_home = default_data_home()
    parsed, target = read_redirect(default_home)
    if not parsed:
        return None
    return Path(target) if target is not None else default_home


def main() -> int:
    found = data_home()
    if found is None:
        sys.stderr.write("RetrellysRAG cannot read config.toml in its default data home.\n")
        return 1
    # Bytes, so a non-ASCII path is not changed by the console code page on Windows.
    sys.stdout.buffer.write(os.fsencode(str(found)) + b"\n")
    sys.stdout.buffer.flush()
    return 0


if __name__ == "__main__":
    sys.exit(main())
