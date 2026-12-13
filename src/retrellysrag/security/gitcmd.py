"""Every `git` call, with the fixed arguments and environment of SEC-093 (ING-081, choice 10).

A repository's own configuration, or the global one, can name programs that git runs even for
read-only commands. Each call therefore carries `-c` overrides, placed before the subcommand
where they win over the system, global and repository configuration:

- `--no-pager`: a pager program.
- `--no-optional-locks`: index refreshes written by a read (ING-081).
- `-c core.fsmonitor=false`: an `fsmonitor` hook program, which `ls-files` runs.
- `-c core.hooksPath=<an empty plugin directory>`: hooks in `.git/hooks` or a configured path.
- `-c log.showSignature=false`: `gpg.program`.
- `-c protocol.allow=never`: the transport of a protocol with no policy of its own.
- `-c protocol.<name>.allow=never` for each of SEC-093's protocols: that transport, which a
  repository setting such as `protocol.ssh.allow=always` would otherwise reopen, so a promisor
  remote's lazy fetch (and its `core.sshCommand`) never starts.

The environment is the scrubbed one of SEC-090 plus `GIT_TERMINAL_PROMPT=0`,
`GIT_NO_LAZY_FETCH=1` and the home variables git reads its global configuration and global
excludes from (ING-015), each only when set. No other `GIT_*` variable is passed.

In M1 only `ls-files` and `config --get` run; every other command is refused before a process
starts until the git roots of M7 (CH-051):

- `config`: `--get` first, then at most `--null`, `--type=<t>` and `--path`, and one name with
  a `.` in it, so no word is read as a `config` subcommand such as `edit` (CH-047).
- `ls-files`: options drawn from `--cached`, `--others`, `--exclude-standard` and `-z`, exact
  strings, each at most once, then optionally `--` and paths, which run under the global
  `--literal-pathspecs` (CH-069). `--modified` runs the clean and process filters, and git
  accepts abbreviations (`--mod`) and bundles (`-cm`), so only an allow-list holds.

`git` is the absolute path found in the absolute entries of `PATH`, never the working
directory: Windows searches the parent's working directory before `PATH` for a bare name (and
`shutil.which` does too), and on POSIX an empty, `.` or relative entry is read in the call's
`cwd`. On Windows only `git.exe` is taken, which is what Git for Windows puts on `PATH`.
"""

from __future__ import annotations

import os
import subprocess
import sys
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from pathlib import Path

from retrellysrag.security.files import private_dir
from retrellysrag.security.subproc import kill_tree, scrub, scrubbed_env

GIT_READ_COMMANDS = frozenset({"ls-files", "config"})
LS_FILES_OPTIONS = frozenset({"--cached", "--others", "--exclude-standard", "-z"})  # CH-069
PROTOCOLS = ("file", "git", "ssh", "http", "https", "ftp", "ftps", "ext")
CONFIG_TYPES = frozenset({"bool", "int", "bool-or-int", "path", "expiry-date", "color"})
_HOME_NAMES = frozenset({"HOME", "XDG_CONFIG_HOME"})
_WINDOWS_HOME_NAMES = frozenset({"USERPROFILE", "HOMEDRIVE", "HOMEPATH"})
_KILL_WAIT_S = 10.0  # [CAL] how long a killed call's pipes are drained after its tree is killed


@dataclass(frozen=True)
class GitResult:
    """What a `git` call returned."""

    returncode: int
    stdout: bytes
    stderr: bytes


def _check_config(args: Sequence[str]) -> None:
    """Refuse a `config` call that is not `--get` plus at most `--null`, `--type=<t>` and
    `--path`, each once, and one name (CH-047): `--get` comes first and the name holds a `.`,
    so no argument can be read as a `config` subcommand (U3-F5)."""
    if not args or args[0] != "--get":
        raise ValueError("git config runs only with --get as its first argument")
    seen: set[str] = set()
    names: list[str] = []
    for arg in args:
        if arg.startswith("--type="):
            flag = "--type"
            if arg.removeprefix("--type=") not in CONFIG_TYPES:
                raise ValueError("git config: unknown --type")
        elif arg in {"--get", "--null", "--path"}:
            flag = arg
        elif arg.startswith("-"):
            raise ValueError("git config: only --get, --null, --type=<t> and --path are allowed")
        else:
            names.append(arg)
            continue
        if flag in seen:
            raise ValueError(f"git config: {flag} given twice")
        seen.add(flag)
    if "--get" not in seen:
        raise ValueError("git config runs only with --get")
    if len(names) != 1:
        raise ValueError("git config --get takes exactly one name")
    if "." not in names[0]:
        raise ValueError("git config --get takes a name of the form section.key")


def _check_ls_files(args: Sequence[str]) -> None:
    """Refuse an `ls-files` call whose options are not drawn from `LS_FILES_OPTIONS`, as exact
    strings and each at most once, before an optional `--` and its paths (CH-069)."""
    seen: set[str] = set()
    for arg in args:
        if arg == "--":
            return  # the rest are paths, read literally under `--literal-pathspecs`
        if arg not in LS_FILES_OPTIONS:
            raise ValueError(
                "git ls-files: only --cached, --others, --exclude-standard and -z, "
                "then -- and paths, are allowed"
            )
        if arg in seen:
            raise ValueError(f"git ls-files: {arg} given twice")
        seen.add(arg)


def _check_command(args: Sequence[str]) -> None:
    """Refuse, before any process starts, a command M1 does not run (SEC-093)."""
    if not args or args[0] not in GIT_READ_COMMANDS:
        raise ValueError("git command refused: M1 runs only ls-files and config --get")
    if args[0] == "config":
        _check_config(args[1:])
    else:
        _check_ls_files(args[1:])


def find_git() -> str | None:
    """The absolute path of `git` from the absolute entries of `PATH` other than the working
    directory, or None. Empty, `.` and relative entries are skipped (U3-F8). A working
    directory that no longer exists is not an error: no entry can be it (U3-F10)."""
    windows = sys.platform == "win32"
    name = "git.exe" if windows else "git"
    try:
        cwd: str | None = os.path.normcase(os.path.abspath(os.getcwd()))
    except OSError:
        cwd = None  # matches no entry below
    # the `PATH` the call's child gets (SEC-090), read through the scrubbed environment
    path = next(
        (v for k, v in scrubbed_env().items() if (k.upper() if windows else k) == "PATH"), ""
    )
    for entry in path.split(os.pathsep):
        if not entry or not os.path.isabs(entry):
            continue
        if os.path.normcase(os.path.abspath(entry)) == cwd:
            continue
        candidate = os.path.join(entry, name)
        if os.path.isfile(candidate) and (windows or os.access(candidate, os.X_OK)):
            return candidate
    return None


def git_env(source: Mapping[str, str], *, windows: bool) -> dict[str, str]:
    """The environment of a `git` call built from ``source`` (SEC-093)."""
    env = scrub(source, windows=windows)
    homes = _HOME_NAMES | _WINDOWS_HOME_NAMES if windows else _HOME_NAMES
    for name, value in source.items():
        if (name.upper() if windows else name) in homes:
            env[name] = value
    env["GIT_TERMINAL_PROMPT"] = "0"
    env["GIT_NO_LAZY_FETCH"] = "1"
    return env


def build_git_call(args: Sequence[str], *, hooks_dir: Path) -> tuple[list[str], dict[str, str]]:
    """The argument list and environment of a `git` call (SEC-093, ING-081).

    Raises `ValueError` for a command M1 does not run, and then `FileNotFoundError` when
    `find_git` finds no `git`.
    """
    _check_command(args)
    git = find_git()
    if git is None:
        raise FileNotFoundError("git is not on PATH")
    overrides = [
        "core.fsmonitor=false",
        f"core.hooksPath={Path(hooks_dir).absolute().as_posix()}",
        "log.showSignature=false",
        "protocol.allow=never",
        *(f"protocol.{name}.allow=never" for name in PROTOCOLS),
    ]
    argv = [git, "--no-pager", "--no-optional-locks"]
    if args[0] == "ls-files":
        argv.append("--literal-pathspecs")
    for override in overrides:
        argv += ["-c", override]
    argv += list(args)
    return argv, git_env(dict(os.environ), windows=sys.platform == "win32")


def run_git(
    args: Sequence[str], *, cwd: Path, hooks_dir: Path, timeout_s: float = 60.0
) -> GitResult:
    """Run one `git` call of `build_git_call` in ``cwd``.

    ``hooks_dir`` is the plugin's empty hooks directory: made when absent, and a directory
    holding anything is refused with `ValueError` before a process starts. A call that outlives
    ``timeout_s`` has its process tree killed and raises `subprocess.TimeoutExpired`; a missing
    `git` raises `FileNotFoundError` (callers check `git_available` first).
    """
    argv, env = build_git_call(args, hooks_dir=hooks_dir)
    private_dir(Path(hooks_dir))
    if any(Path(hooks_dir).iterdir()):
        raise ValueError("the plugin's git hooks directory is not empty")
    proc = subprocess.Popen(
        argv,
        cwd=cwd,
        env=env,
        stdin=subprocess.DEVNULL,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        creationflags=subprocess.CREATE_NO_WINDOW if sys.platform == "win32" else 0,
    )
    try:
        stdout, stderr = proc.communicate(timeout=timeout_s)
    except subprocess.TimeoutExpired:
        kill_tree(proc.pid)
        proc.communicate(timeout=_KILL_WAIT_S)
        raise
    return GitResult(proc.returncode, stdout, stderr)


def git_available() -> bool:
    """True when `find_git` finds `git` on `PATH`. A boolean for the callers that fall back
    without git (ING-015): an operating-system error from the search (`OSError`, `ValueError`)
    is `False`; any other error is a defect and propagates (U3-F10)."""
    try:
        return find_git() is not None
    except (OSError, ValueError):
        return False
