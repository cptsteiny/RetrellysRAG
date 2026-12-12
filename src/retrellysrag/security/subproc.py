"""Child processes: the scrubbed environment and the process-tree kill (SEC-090).

Parser children (ING-103) and `git` (SEC-093) start with `scrubbed_env()`: only `PATH`, the
temporary directory variables, the locale variables, SEC-121's two offline flags (always set
to `1`, so a child is offline whether or not the server set them) and, on Windows, the
variables the interpreter, its standard library and the C runtime read, each only when set.
On Windows names compare without regard to case. A name holding `KEY`, `TOKEN`, `SECRET`,
`PASSWORD` or `CREDENTIAL`, in any case, is never passed, whatever list it is on.

`kill_tree` ends a process and every process under it. On Windows the interpreter of a uv
virtual environment is a launcher whose child is the real interpreter, so a kill of the one
pid would leave the work running.
"""

from __future__ import annotations

import os
import sys
from collections.abc import Mapping

import psutil

OFFLINE_FLAGS = {"HF_HUB_OFFLINE": "1", "TRANSFORMERS_OFFLINE": "1"}  # SEC-121
SECRET_WORDS = ("KEY", "TOKEN", "SECRET", "PASSWORD", "CREDENTIAL")
_NAMES = frozenset({"PATH", "TMPDIR", "LANG", "LANGUAGE"})  # plus every `LC_*` name
_WINDOWS_NAMES = frozenset(
    {
        "TEMP",
        "TMP",
        "SYSTEMROOT",  # side-by-side assemblies, sockets, the fallback temporary directory
        "WINDIR",
        "COMSPEC",  # `subprocess` with a shell
        "PATHEXT",  # `shutil.which`
        "PROCESSOR_ARCHITECTURE",  # `platform.machine`
        "PROCESSOR_ARCHITEW6432",
    }
)


def has_secret_word(name: str) -> bool:
    """True when ``name`` holds one of SEC-090's secret words, in any case."""
    upper = name.upper()
    return any(word in upper for word in SECRET_WORDS)


def scrub(source: Mapping[str, str], *, windows: bool) -> dict[str, str]:
    """SEC-090's rule applied to ``source``: the names a child may receive, with the offline
    flags set. ``windows`` selects the Windows names and case-blind comparison."""
    names = _NAMES | _WINDOWS_NAMES if windows else _NAMES
    env: dict[str, str] = {}
    for name, value in source.items():
        if has_secret_word(name):
            continue  # wins over every name above (CH-047)
        key = name.upper() if windows else name
        if key in names or key.startswith("LC_"):
            env[name] = value
    env.update(OFFLINE_FLAGS)
    return env


def scrubbed_env() -> dict[str, str]:
    """The environment of a child process (SEC-090), built from this process's environment."""
    return scrub(dict(os.environ), windows=sys.platform == "win32")


def kill_tree(pid: int, *, timeout_s: float = 5.0) -> None:
    """Kill the process ``pid`` and every process under it, and wait up to ``timeout_s`` for
    them to end; a process of ours is reaped by the wait.

    Each process is suspended before its children are read, so none can start a child that
    the kill misses. A process already gone is skipped; any other `psutil` error (for example
    `AccessDenied`) propagates.
    """
    try:
        root = psutil.Process(pid)
    except psutil.NoSuchProcess:
        return
    tree: list[psutil.Process] = []
    frontier = [root]
    while frontier:
        process = frontier.pop()
        try:
            process.suspend()
            children = process.children()
        except psutil.NoSuchProcess:
            continue
        tree.append(process)
        frontier.extend(children)
    for process in tree:
        try:
            process.kill()
        except psutil.NoSuchProcess:
            pass
    psutil.wait_procs(tree, timeout=timeout_s)
