"""`git` with SEC-093's fixed arguments and environment (M1 P2 plan Task 8, choice 10).

The hostile-configuration test builds a repository whose configuration, and then a global
configuration under a temporary home, name a script for every mechanism SEC-093 lists. Each
script appends to its own marker file, so a failure names the mechanism that ran.
"""

from __future__ import annotations

import os
import shutil
import stat
import subprocess
import sys
from collections.abc import Iterator
from pathlib import Path
from typing import Any

import psutil
import pytest

from retrellysrag.security import gitcmd
from retrellysrag.security.gitcmd import (
    GIT_READ_COMMANDS,
    build_git_call,
    git_available,
    run_git,
)
from tests.support.procs import stop, wait_for

WINDOWS = sys.platform == "win32"
PROTOCOLS = ("file", "git", "ssh", "http", "https", "ftp", "ftps", "ext")
DISCOVERY = ["ls-files", "--cached", "--others", "--exclude-standard", "-z"]  # ING-015
ALLOWED_CALLS = [
    DISCOVERY,
    ["ls-files"],
    ["ls-files", "-z", "--others", "--", "docs[1]", "-m", "--"],  # after `--`, only paths
    ["config", "--get", "core.bare"],
    ["config", "--get", "--null", "--type=bool", "core.bare"],
    ["config", "--get", "--path", "core.excludesFile"],
]
HOOK_NAMES = (
    "post-index-change",
    "reference-transaction",
    "pre-auto-gc",
    "post-checkout",
    "post-merge",
    "pre-commit",
    "post-commit",
    "post-rewrite",
    "push-to-checkout",
    "fsmonitor-watchman",
)
MECHANISMS = ("fsmonitor", "hook", "gpg", "textconv", "ssh")
needs_git = pytest.mark.skipif(shutil.which("git") is None, reason="git is not on PATH")


def _fixed(hooks_dir: Path) -> list[tuple[str, ...]]:
    """SEC-093's fixed arguments and ING-081's `--no-optional-locks`, as the spec states them."""
    return [
        ("--no-pager",),
        ("--no-optional-locks",),
        ("-c", "core.fsmonitor=false"),
        ("-c", f"core.hooksPath={hooks_dir.absolute().as_posix()}"),
        ("-c", "log.showSignature=false"),
        ("-c", "protocol.allow=never"),
        *(("-c", f"protocol.{name}.allow=never") for name in PROTOCOLS),
    ]


FIXED_IDS = [
    "no-pager",
    "no-optional-locks",
    "fsmonitor",
    "hooksPath",
    "showSignature",
    "protocol.allow",
    *(f"protocol.{name}.allow" for name in PROTOCOLS),
]
FIXED_ENV = {"GIT_NO_LAZY_FETCH": "1", "GIT_TERMINAL_PROMPT": "0"}


def _before_subcommand(argv: list[str], item: tuple[str, ...], subcommand: str) -> bool:
    """True when `item` stands as consecutive arguments ahead of the subcommand, where git
    reads it as a global option (after the subcommand `-c` means something else)."""
    end = argv.index(subcommand)
    return any(tuple(argv[i : i + len(item)]) == item for i in range(1, end - len(item) + 1))


class _Spy:
    """Stands in for `subprocess.Popen`: records each call; runs the real one when asked."""

    def __init__(self, real: bool) -> None:
        self.calls: list[tuple[list[str], dict[str, Any]]] = []
        self.real = real
        self.started: list[subprocess.Popen[bytes]] = []

    def __call__(self, argv: list[str], **kwargs: Any) -> Any:
        self.calls.append((list(argv), dict(kwargs)))
        if self.real:
            proc = _REAL_POPEN(argv, **kwargs)
            self.started.append(proc)
            return proc
        return _Done()


class _Done:
    pid = 0
    returncode = 0

    def communicate(self, timeout: float | None = None) -> tuple[bytes, bytes]:
        return b"", b""


_REAL_POPEN = subprocess.Popen


@pytest.fixture
def spy(monkeypatch: pytest.MonkeyPatch) -> Iterator[_Spy]:
    s = _Spy(real=True)
    monkeypatch.setattr(subprocess, "Popen", s)
    try:
        yield s
    finally:
        for proc in s.started:
            stop(proc)  # type: ignore[arg-type]


@pytest.fixture
def fake_git(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    """A stand-in `git`, alone on `PATH`, for tests whose `Popen` is a spy: the program a call
    must name by its absolute path (SEC-093)."""
    bin_dir = tmp_path / "fake-bin"
    bin_dir.mkdir()
    path = bin_dir / ("git.exe" if WINDOWS else "git")
    path.write_text("#!/bin/sh\nexit 0\n", encoding="utf-8", newline="\n")
    path.chmod(path.stat().st_mode | stat.S_IXUSR | stat.S_IXGRP | stat.S_IXOTH)
    monkeypatch.setenv("PATH", str(bin_dir))
    return path


@pytest.fixture
def home(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    """A temporary home for git's global configuration (SEC-093's home variables)."""
    path = tmp_path / "home"
    path.mkdir()
    monkeypatch.setenv("HOME", str(path))
    monkeypatch.setenv("USERPROFILE", str(path))
    for name in ("XDG_CONFIG_HOME", "HOMEDRIVE", "HOMEPATH"):
        monkeypatch.delenv(name, raising=False)
    for name in list(os.environ):
        if name.upper().startswith("GIT_"):
            monkeypatch.delenv(name)
    return path


def _setup_git(cwd: Path, *args: str) -> None:
    """A git call of the test's own set-up (not under test), with the test's environment."""
    subprocess.run(["git", *args], cwd=cwd, check=True, capture_output=True, timeout=60)


def _write_script(path: Path, marker: Path) -> Path:
    path.write_text(
        f'#!/bin/sh\necho "$0 $*" >> "{marker.as_posix()}"\nexit 1\n',
        encoding="utf-8",
        newline="\n",
    )
    path.chmod(path.stat().st_mode | stat.S_IXUSR | stat.S_IXGRP | stat.S_IXOTH)
    return path


def _hostile_repo(base: Path, home: Path, scope: str) -> tuple[Path, Path]:
    """A repository set up so that each mechanism of SEC-093 has a script to run, its keys in
    the repository's configuration (`scope == "repository"`) or the global one (`"global"`).

    For the promisor remote the index holds a `.gitignore` marked skip-worktree whose blob is
    missing, so `ls-files --exclude-standard` reads it from the index and git, unless stopped,
    fetches it lazily over `ssh` through `core.sshCommand`.
    """
    scripts, markers, repo = base / "scripts", base / "markers", base / "repo"
    for path in (scripts, markers, repo, scripts / "hooks"):
        path.mkdir(parents=True)
    script = {name: _write_script(scripts / f"{name}.sh", markers / name) for name in MECHANISMS}
    for hook in HOOK_NAMES:
        _write_script(scripts / "hooks" / hook, markers / "hook")

    _setup_git(repo, "init", "-q")
    (repo / ".gitignore").write_text("ignored.txt\n", encoding="utf-8")
    (repo / ".gitattributes").write_text("* diff=evil\n", encoding="utf-8")
    (repo / "a.txt").write_text("a\n", encoding="utf-8")
    (repo / "ignored.txt").write_text("i\n", encoding="utf-8")
    _setup_git(repo, "add", ".gitignore", ".gitattributes", "a.txt")
    blob = subprocess.run(
        ["git", "rev-parse", ":.gitignore"], cwd=repo, check=True, capture_output=True, text=True
    ).stdout.strip()
    _setup_git(repo, "update-index", "--skip-worktree", ".gitignore")
    (repo / ".gitignore").unlink()
    loose = repo / ".git" / "objects" / blob[:2] / blob[2:]
    loose.chmod(stat.S_IWRITE | stat.S_IREAD)  # git writes objects read-only (Windows refuses)
    loose.unlink()
    for hook in HOOK_NAMES:
        _write_script(repo / ".git" / "hooks" / hook, markers / "hook")

    repo_keys = {
        "core.repositoryformatversion": "1",
        "extensions.partialClone": "origin",
        "remote.origin.url": "ssh://example.invalid/repo.git",
        "remote.origin.promisor": "true",
        "protocol.ssh.allow": "always",
    }
    hostile = {
        "core.fsmonitor": script["fsmonitor"].as_posix(),
        "core.hooksPath": (scripts / "hooks").as_posix(),
        "gpg.program": script["gpg"].as_posix(),
        "log.showSignature": "true",
        "diff.evil.textconv": script["textconv"].as_posix(),
        "core.sshCommand": script["ssh"].as_posix(),
    }
    for key, value in repo_keys.items():
        _setup_git(repo, "config", key, value)
    if scope == "repository":
        for key, value in hostile.items():
            _setup_git(repo, "config", key, value)
    else:
        lines = ["[core]"]
        lines += [f'\tfsmonitor = "{hostile["core.fsmonitor"]}"']
        lines += [f'\thooksPath = "{hostile["core.hooksPath"]}"']
        lines += [f'\tsshCommand = "{hostile["core.sshCommand"]}"']
        lines += ["[gpg]", f'\tprogram = "{hostile["gpg.program"]}"']
        lines += ["[log]", "\tshowSignature = true"]
        lines += ['[diff "evil"]', f'\ttextconv = "{hostile["diff.evil.textconv"]}"']
        (home / ".gitconfig").write_text("\n".join(lines) + "\n", encoding="utf-8")
    return repo, markers


def _markers(markers: Path) -> dict[str, str]:
    return {p.name: p.read_text(encoding="utf-8") for p in sorted(markers.iterdir())}


@pytest.mark.slow
@pytest.mark.parametrize("scope", ["repository", "global"])
def test_hostile_configuration_runs_no_script__SEC_093(
    scope: str, tmp_path: Path, home: Path, spy: _Spy
) -> None:
    if shutil.which("git") is None:  # CI has git, so it runs there
        assert not git_available()
        pytest.skip("git is not on PATH")
    assert git_available()
    repo, markers = _hostile_repo(tmp_path / "work", home, scope)
    spy.calls.clear()
    hooks_dir = tmp_path / "plugin-hooks"

    listed = run_git(DISCOVERY, cwd=repo, hooks_dir=hooks_dir)
    bare = run_git(["config", "--get", "core.bare"], cwd=repo, hooks_dir=hooks_dir)

    assert _markers(markers) == {}
    assert listed.returncode == 0, listed.stderr
    # The skip-worktree `.gitignore` cannot be read without the fetch, so nothing is ignored.
    listed_names = set(listed.stdout.split(b"\0")) - {b""}
    assert listed_names == {b".gitignore", b".gitattributes", b"a.txt", b"ignored.txt"}
    assert (bare.returncode, bare.stdout.strip()) == (0, b"false")
    assert len(spy.calls) == 2
    for argv, kwargs in spy.calls:
        subcommand = "ls-files" if "ls-files" in argv else "config"
        for item in _fixed(hooks_dir):
            assert _before_subcommand(argv, item, subcommand), (item, argv)
        for name, value in FIXED_ENV.items():
            assert kwargs["env"][name] == value


@pytest.mark.slow
@needs_git
@pytest.mark.parametrize("scope", ["repository", "global"])
def test_hostile_repository_is_hostile__SEC_093(scope: str, tmp_path: Path, home: Path) -> None:
    """The fixture's control: a plain `git` without the fixed arguments runs the scripts that an
    M1 command can reach, so the hostile test's empty marker set means something."""
    repo, markers = _hostile_repo(tmp_path / "work", home, scope)
    subprocess.run(["git", *DISCOVERY], cwd=repo, capture_output=True, timeout=60)
    found = _markers(markers)
    assert "fsmonitor" in found and "ssh" in found, found


@pytest.mark.parametrize("item", [*range(len(FIXED_IDS)), *FIXED_ENV], ids=[*FIXED_IDS, *FIXED_ENV])
def test_each_fixed_argument_is_required__SEC_093(
    item: int | str, tmp_path: Path, monkeypatch: pytest.MonkeyPatch, fake_git: Path
) -> None:
    hooks_dir = tmp_path / "plugin-hooks"
    spy = _Spy(real=False)
    monkeypatch.setattr(subprocess, "Popen", spy)
    for args in ALLOWED_CALLS:
        argv, env = build_git_call(args, hooks_dir=hooks_dir)
        assert argv[0] == str(fake_git) and argv[-len(args) :] == args
        if isinstance(item, int):
            assert _before_subcommand(argv, _fixed(hooks_dir)[item], args[0]), argv
        else:
            assert env[item] == FIXED_ENV[item]
        spy.calls.clear()
        run_git(args, cwd=tmp_path, hooks_dir=hooks_dir)
        assert len(spy.calls) == 1
        called_argv, kwargs = spy.calls[0]
        assert (called_argv, kwargs["env"]) == (argv, env)  # exactly what build_git_call made
        assert kwargs["cwd"] == tmp_path


REFUSED = [
    ["fetch"],
    ["checkout", "main"],
    ["-c", "x=y", "status"],
    ["status"],
    ["log"],
    ["rev-parse", "HEAD"],
    ["describe"],
    ["config", "user.name", "x"],
    ["config", "--get", "--edit"],
    ["config", "--unset", "a.b"],
    ["config", "--get", "a.b", "c.d"],
    ["config", "core.bare"],
    ["config", "--null", "core.bare"],
    ["config", "--get"],
    ["config", "--get", "--get", "a.b"],
    ["config", "--get", "--null", "--null", "a.b"],
    ["config", "--get", "--type", "bool", "a.b"],
    ["config", "--get", "--type=evil", "a.b"],
    ["config", "--get", "-z", "a.b"],
    ["config", "--get", "--file=x", "a.b"],
    ["config", "--get-regexp", "a"],
    ["config", "--get", "-e"],
    # U3-F5: a subcommand word is never the name, and `--get` comes first
    ["config", "edit", "--get"],
    ["config", "get", "--get"],
    ["config", "list", "--get"],
    ["config", "--get", "edit"],
    ["config", "--null", "--get", "a.b"],
    # U3-F4: `ls-files` takes only discovery's options, as exact strings, each once
    ["ls-files", "--modified"],
    ["ls-files", "--mod"],
    ["ls-files", "-m"],
    ["ls-files", "-cm"],
    ["ls-files", "-d"],
    ["ls-files", "--deleted"],
    ["ls-files", "--with-tree=x"],
    ["ls-files", "--exclude-standard=x"],
    ["ls-files", "--cached", "--cached"],
    ["ls-files", "-z", "--others", "-z"],
    ["ls-files", "--cached", "-m", "--", "a.txt"],
    ["ls-files", "a.txt"],
    ["ls-files", "a.txt", "--"],
    ["ls-files", "--others", "a.txt"],
    [],
]


@pytest.mark.parametrize("args", REFUSED, ids=[" ".join(a) or "empty" for a in REFUSED])
def test_only_m1_subcommands_run__SEC_093(
    args: list[str], tmp_path: Path, monkeypatch: pytest.MonkeyPatch, fake_git: Path
) -> None:
    spy = _Spy(real=False)
    monkeypatch.setattr(subprocess, "Popen", spy)
    with pytest.raises(ValueError):
        build_git_call(args, hooks_dir=tmp_path / "hooks")
    with pytest.raises(ValueError):
        run_git(args, cwd=tmp_path, hooks_dir=tmp_path / "hooks")
    assert spy.calls == []
    assert not (tmp_path / "hooks").exists()  # a refused call changes nothing


def test_m1_subcommands_allowed__SEC_093(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, fake_git: Path
) -> None:
    assert GIT_READ_COMMANDS == frozenset({"ls-files", "config"})
    spy = _Spy(real=False)
    monkeypatch.setattr(subprocess, "Popen", spy)
    for args in ALLOWED_CALLS:
        run_git(args, cwd=tmp_path, hooks_dir=tmp_path / "hooks")
    assert len(spy.calls) == len(ALLOWED_CALLS)


def test_hooks_dir_is_kept_empty__SEC_093(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, fake_git: Path
) -> None:
    """`core.hooksPath` names an empty directory the plugin owns: made when absent, and a
    directory holding anything is refused before a process starts."""
    spy = _Spy(real=False)
    monkeypatch.setattr(subprocess, "Popen", spy)
    hooks_dir = tmp_path / "cache" / "git-hooks"
    run_git(["config", "--get", "core.bare"], cwd=tmp_path, hooks_dir=hooks_dir)
    assert hooks_dir.is_dir() and list(hooks_dir.iterdir()) == []
    (hooks_dir / "post-index-change").write_text("#!/bin/sh\n", encoding="utf-8")
    spy.calls.clear()
    with pytest.raises(ValueError):
        run_git(["config", "--get", "core.bare"], cwd=tmp_path, hooks_dir=hooks_dir)
    assert spy.calls == []


@pytest.mark.slow
@needs_git
def test_git_reads_global_excludes_only_through_home__SEC_093__ING_015(
    tmp_path: Path, home: Path, spy: _Spy, monkeypatch: pytest.MonkeyPatch
) -> None:
    excludes = home / "global-excludes"
    excludes.write_text("secret-notes.txt\n", encoding="utf-8")
    (home / ".gitconfig").write_text(
        f'[core]\n\texcludesFile = "{excludes.as_posix()}"\n', encoding="utf-8"
    )
    repo = tmp_path / "repo"
    repo.mkdir()
    _setup_git(repo, "init", "-q")
    (repo / "kept.txt").write_text("k\n", encoding="utf-8")
    (repo / "secret-notes.txt").write_text("s\n", encoding="utf-8")
    spy.calls.clear()
    if WINDOWS:  # U3-F3: git finds its global configuration through `USERPROFILE` alone
        monkeypatch.delenv("HOME", raising=False)
    monkeypatch.setenv("GIT_DIR", str(tmp_path / "not-a-repository"))
    monkeypatch.setenv("GIT_CONFIG_GLOBAL", str(tmp_path / "elsewhere.gitconfig"))
    for name, value in {"MY_API_KEY": "k", "GH_TOKEN": "t", "AWS_SECRET_ACCESS_KEY": "s"}.items():
        monkeypatch.setenv(name, value)

    result = run_git(DISCOVERY, cwd=repo, hooks_dir=tmp_path / "plugin-hooks")

    assert result.returncode == 0, result.stderr
    assert set(result.stdout.split(b"\0")) - {b""} == {b"kept.txt"}
    (_, kwargs) = spy.calls[-1]
    env = kwargs["env"]
    assert not {"MY_API_KEY", "GH_TOKEN", "AWS_SECRET_ACCESS_KEY"} & set(env)
    assert {n for n in env if n.upper().startswith("GIT_")} == set(FIXED_ENV)
    if WINDOWS:
        assert "HOME" not in env and env["USERPROFILE"] == str(home)
    else:
        assert env["HOME"] == str(home)


@pytest.mark.parametrize("windows", [False, True], ids=["posix", "windows"])
def test_home_variables_passed_only_when_set__SEC_093(windows: bool) -> None:
    source = {
        "HOME": "h",
        "UserProfile": "u",
        "HOMEDRIVE": "C:",
        "XDG_CONFIG_HOME": "x",
        "GIT_DIR": "d",
        "GIT_CONFIG_GLOBAL": "g",
        "Path": "p",
        "PATH": "p",
    }
    env = gitcmd.git_env(source, windows=windows)
    homes = {"HOME", "XDG_CONFIG_HOME"} | ({"UserProfile", "HOMEDRIVE"} if windows else set())
    assert homes <= set(env)
    assert "HOMEPATH" not in env  # not set, so not passed
    if not windows:
        assert "UserProfile" not in env and "HOMEDRIVE" not in env
    assert {n for n in env if n.upper().startswith("GIT_")} == set(FIXED_ENV)
    assert all(env[name] == value for name, value in FIXED_ENV.items())


# The stand-in for a slow `git`: it starts a grandchild, as the Windows `git.exe` launcher and a
# venv interpreter do, writes the grandchild's pid and sleeps.
_TREE_CHILD = """
import os, subprocess, sys, time
grandchild = subprocess.Popen([sys.executable, "-c", "import time; time.sleep(120)"])
with open(sys.argv[1] + ".part", "w") as out:
    out.write(str(grandchild.pid))
os.replace(sys.argv[1] + ".part", sys.argv[1])
time.sleep(120)
"""


def _gone(pid: int) -> bool:
    try:
        return psutil.Process(pid).status() == psutil.STATUS_ZOMBIE
    except psutil.NoSuchProcess:
        return True


@pytest.mark.slow
def test_timeout_kills_the_tree__SEC_093(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, fake_git: Path
) -> None:
    """A call that outlives its timeout has its whole process tree killed before the error
    returns: a kill of the direct child alone leaves the grandchild running (U3-F2)."""
    started: list[subprocess.Popen[bytes]] = []
    tree: list[psutil.Process] = []
    pid_file = tmp_path / "grandchild.pid"

    def slow_git(argv: list[str], **kwargs: Any) -> subprocess.Popen[bytes]:
        proc = _REAL_POPEN([sys.executable, "-c", _TREE_CHILD, str(pid_file)], **kwargs)
        started.append(proc)
        # The tree exists before `run_git`'s timeout starts to run.
        wait_for(pid_file.exists, timeout=60, what="the grandchild's pid")
        root = psutil.Process(proc.pid)
        tree.extend([root, *root.children(recursive=True)])
        return proc

    monkeypatch.setattr(subprocess, "Popen", slow_git)
    try:
        with pytest.raises(subprocess.TimeoutExpired):
            run_git(DISCOVERY, cwd=tmp_path, hooks_dir=tmp_path / "hooks", timeout_s=1.0)
        assert len(started) == 1
        grandchild = int(pid_file.read_text(encoding="utf-8"))
        assert grandchild in {p.pid for p in tree}
        assert started[0].poll() is not None  # ended and reaped before run_git returned
        # `kill_tree` waits for each member; the bound only absorbs the system's reaping of
        # an orphan (a grandchild left alive sleeps 120 s).
        wait_for(
            lambda: all(_gone(p.pid) for p in tree), timeout=10, what="the git call's tree ending"
        )
    finally:
        for member in tree:
            try:
                member.kill()
            except psutil.Error:
                pass
        for proc in started:
            stop(proc)  # type: ignore[arg-type]


def test_ls_files_runs_with_literal_pathspecs__SEC_093(tmp_path: Path, fake_git: Path) -> None:
    """Paths after `--` run under git's `--literal-pathspecs`, a global option placed before the
    subcommand, so a root named `docs[1]` is not a glob and a leading `:` is not magic."""
    for args in ([*DISCOVERY, "--", "docs[1]"], ["ls-files"]):
        argv, _ = build_git_call(args, hooks_dir=tmp_path / "hooks")
        assert _before_subcommand(argv, ("--literal-pathspecs",), "ls-files"), argv


@pytest.mark.slow
@needs_git
def test_ls_files_paths_are_literal__SEC_093(tmp_path: Path, home: Path) -> None:
    repo = tmp_path / "repo"
    repo.mkdir()
    _setup_git(repo, "init", "-q")
    for folder in ("docs[1]", "docs1"):
        (repo / folder).mkdir()
        for name in ("n[1].txt", "n1.txt"):
            (repo / folder / name).write_text("a\n", encoding="utf-8")
    # As a glob, `docs[1]/n[1].txt` also matches `docs1/n1.txt` and the two names between.
    result = run_git(
        ["ls-files", "--others", "-z", "--", "docs[1]/n[1].txt"],
        cwd=repo,
        hooks_dir=tmp_path / "hooks",
    )
    assert result.returncode == 0, result.stderr
    assert set(result.stdout.split(b"\0")) - {b""} == {b"docs[1]/n[1].txt"}


def test_scrubbed_git_env_follows_the_platform__SEC_093(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, fake_git: Path
) -> None:
    """`build_git_call` applies this system's rules (U3-F3): on Windows the home variables
    `USERPROFILE`, `HOMEDRIVE` and `HOMEPATH` and the interpreter's `SYSTEMROOT`; on POSIX none
    of them, even when set."""
    windows_names = {"USERPROFILE", "HOMEDRIVE", "HOMEPATH", "SYSTEMROOT"}
    monkeypatch.setenv("USERPROFILE", str(tmp_path / "profile"))
    monkeypatch.setenv("HOMEDRIVE", "C:")
    monkeypatch.setenv("HOMEPATH", "\\profile")
    if not WINDOWS:
        monkeypatch.setenv("SYSTEMROOT", "not-a-posix-name")
    _, env = build_git_call(["config", "--get", "core.bare"], hooks_dir=tmp_path / "hooks")
    present = {name.upper() for name in env} & windows_names
    if WINDOWS:
        assert present == windows_names
        upper = {name.upper(): value for name, value in env.items()}
        assert upper["USERPROFILE"] == str(tmp_path / "profile")
        assert upper["SYSTEMROOT"] == os.environ["SYSTEMROOT"]
    else:
        assert present == set()


def _plant_git(folder: Path, marker: Path) -> Path:
    """A `git` in ``folder`` that a search of the working directory would run: a script that
    writes ``marker`` on POSIX; on Windows a `git.exe` that is not a program, so running it
    fails the call."""
    if WINDOWS:
        planted = folder / "git.exe"
        planted.write_bytes(b"not a program")
        return planted
    return _write_script(folder / "git", marker)


def test_git_is_resolved_from_absolute_path_entries_only__SEC_093(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, fake_git: Path
) -> None:
    """U3-F8: `git` is found only in absolute `PATH` entries other than the working directory;
    an empty, `.` or relative entry is never searched, and with none left `git` is missing."""
    cwd = tmp_path / "server-cwd"
    (cwd / "rel-bin").mkdir(parents=True)
    _plant_git(cwd, tmp_path / "planted-ran")
    _plant_git(cwd / "rel-bin", tmp_path / "planted-ran")
    monkeypatch.chdir(cwd)
    bin_dir = str(fake_git.parent)
    monkeypatch.setenv("PATH", os.pathsep.join([".", "", "rel-bin", str(cwd), bin_dir]))
    argv, _ = build_git_call(["config", "--get", "core.bare"], hooks_dir=tmp_path / "hooks")
    assert argv[0] == str(fake_git)
    assert git_available()

    monkeypatch.setenv("PATH", os.pathsep.join([".", "", str(cwd)]))
    assert not git_available()
    with pytest.raises(FileNotFoundError):
        build_git_call(["config", "--get", "core.bare"], hooks_dir=tmp_path / "hooks")
    with pytest.raises(ValueError):  # a refused call is refused before git is looked for
        build_git_call(["status"], hooks_dir=tmp_path / "hooks")


@pytest.mark.slow
@needs_git
def test_git_in_the_working_directory_is_not_run__SEC_093(
    tmp_path: Path, home: Path, spy: _Spy, monkeypatch: pytest.MonkeyPatch
) -> None:
    """U3-F8: a cloned repository that is the server's working directory and the call's `cwd`
    holds a `git` at its top and in `tools/`; with `.`, an empty entry and `tools` first on
    `PATH`, the real git runs."""
    real = shutil.which("git")  # before the change of directory: Windows searches it first
    assert real is not None
    real_dir = os.path.dirname(os.path.abspath(real))
    repo = tmp_path / "repo"
    repo.mkdir()
    _setup_git(repo, "init", "-q")
    marker = tmp_path / "planted-ran"
    (repo / "tools").mkdir()
    _plant_git(repo, marker)
    _plant_git(repo / "tools", marker)
    monkeypatch.chdir(repo)
    monkeypatch.setenv("PATH", os.pathsep.join([".", "", "tools", real_dir]))
    spy.calls.clear()

    result = run_git(["config", "--get", "core.bare"], cwd=repo, hooks_dir=tmp_path / "hooks")

    assert not marker.exists()
    assert (result.returncode, result.stdout.strip()) == (0, b"false"), result.stderr
    program = Path(spy.calls[-1][0][0])
    assert program.is_absolute() and program.parent != repo


@pytest.mark.parametrize("how", ["removed", "patched"])
def test_git_is_found_when_the_working_directory_is_gone__SEC_093(
    how: str, tmp_path: Path, monkeypatch: pytest.MonkeyPatch, fake_git: Path
) -> None:
    """U3-F10: the server's working directory removed under it (POSIX; Windows cannot remove a
    directory in use, so `getcwd` fails by patch there, and in the second case on every system)
    leaves `git_available` a plain `True` and `build_git_call` working, and the relative
    entries are still skipped. A working directory that no longer exists cannot be the entry
    to skip, so it never raises."""
    server_cwd = tmp_path / "server-cwd"
    server_cwd.mkdir()
    monkeypatch.chdir(server_cwd)
    if how == "removed" and not WINDOWS:
        server_cwd.rmdir()
        with pytest.raises(FileNotFoundError):
            os.getcwd()  # the premise: the platform really reports the directory gone
    else:

        def gone() -> str:
            raise FileNotFoundError(2, "No such file or directory")

        monkeypatch.setattr(os, "getcwd", gone)
    monkeypatch.setenv("PATH", os.pathsep.join(["", ".", "rel-bin", str(fake_git.parent)]))

    assert git_available() is True
    argv, _ = build_git_call(["config", "--get", "core.bare"], hooks_dir=tmp_path / "hooks")
    assert argv[0] == str(fake_git)

    monkeypatch.setenv("PATH", os.pathsep.join(["", ".", "rel-bin"]))
    assert git_available() is False


def test_a_git_that_cannot_run_is_skipped__SEC_093(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, fake_git: Path
) -> None:
    """U3-F10: an earlier `PATH` entry whose `git` cannot be run is passed over for the working
    one: a file without the execute bit (POSIX only: Windows has no such bit) and a directory
    of that name (every system). Taken, either would make `git_available` true and `Popen`
    raise."""
    name = fake_git.name
    folders = {"directory": tmp_path / "dir-bin"}
    (folders["directory"] / name).mkdir(parents=True)
    if not WINDOWS:
        folders["not-executable"] = tmp_path / "plain-bin"
        folders["not-executable"].mkdir()
        plain = folders["not-executable"] / name
        plain.write_text("#!/bin/sh\nexit 0\n", encoding="utf-8", newline="\n")
        plain.chmod(0o644)
    for kind, folder in folders.items():
        monkeypatch.setenv("PATH", os.pathsep.join([str(folder), str(fake_git.parent)]))
        assert gitcmd.find_git() == str(fake_git), kind
        argv, _ = build_git_call(["config", "--get", "core.bare"], hooks_dir=tmp_path / "hooks")
        assert argv[0] == str(fake_git), kind

        monkeypatch.setenv("PATH", str(folder))
        assert gitcmd.find_git() is None, kind
        assert git_available() is False, kind


@pytest.mark.parametrize(
    "error",
    [OSError(5, "I/O error"), PermissionError(13, "denied"), ValueError("embedded null byte")],
)
def test_git_available_is_false_when_the_search_cannot_run__SEC_093(
    error: Exception, monkeypatch: pytest.MonkeyPatch, fake_git: Path
) -> None:
    """U3-F10: `git_available` answers a boolean for ING-015's fallback: an operating-system
    error from the search is `False` (git cannot be used), where a mistake in the code
    (an error of any other class) is not swallowed."""
    assert git_available() is True

    def broken() -> dict[str, str]:
        raise error

    monkeypatch.setattr(gitcmd, "scrubbed_env", broken)
    assert git_available() is False

    def bug() -> dict[str, str]:
        raise RuntimeError("a bug, not a missing git")

    monkeypatch.setattr(gitcmd, "scrubbed_env", bug)
    with pytest.raises(RuntimeError):
        git_available()
