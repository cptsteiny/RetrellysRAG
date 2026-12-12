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

import pytest

from retrellysrag.security import gitcmd
from retrellysrag.security.gitcmd import (
    GIT_READ_COMMANDS,
    build_git_call,
    git_available,
    run_git,
)
from tests.support.procs import stop

WINDOWS = sys.platform == "win32"
PROTOCOLS = ("file", "git", "ssh", "http", "https", "ftp", "ftps", "ext")
DISCOVERY = ["ls-files", "--cached", "--others", "--exclude-standard", "-z"]  # ING-015
ALLOWED_CALLS = [
    DISCOVERY,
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
    item: int | str, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    hooks_dir = tmp_path / "plugin-hooks"
    spy = _Spy(real=False)
    monkeypatch.setattr(subprocess, "Popen", spy)
    for args in ALLOWED_CALLS:
        argv, env = build_git_call(args, hooks_dir=hooks_dir)
        assert argv[0] == "git" and argv[-len(args) :] == args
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
    [],
]


@pytest.mark.parametrize("args", REFUSED, ids=[" ".join(a) or "empty" for a in REFUSED])
def test_only_m1_subcommands_run__SEC_093(
    args: list[str], tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    spy = _Spy(real=False)
    monkeypatch.setattr(subprocess, "Popen", spy)
    with pytest.raises(ValueError):
        build_git_call(args, hooks_dir=tmp_path / "hooks")
    with pytest.raises(ValueError):
        run_git(args, cwd=tmp_path, hooks_dir=tmp_path / "hooks")
    assert spy.calls == []
    assert not (tmp_path / "hooks").exists()  # a refused call changes nothing


def test_m1_subcommands_allowed__SEC_093(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    assert GIT_READ_COMMANDS == frozenset({"ls-files", "config"})
    spy = _Spy(real=False)
    monkeypatch.setattr(subprocess, "Popen", spy)
    for args in ALLOWED_CALLS:
        run_git(args, cwd=tmp_path, hooks_dir=tmp_path / "hooks")
    assert len(spy.calls) == len(ALLOWED_CALLS)


def test_hooks_dir_is_kept_empty__SEC_093(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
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


@pytest.mark.slow
def test_timeout_kills_the_tree__SEC_093(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """A call that outlives its timeout has its process tree killed before the error returns."""
    started: list[subprocess.Popen[bytes]] = []

    def slow_git(argv: list[str], **kwargs: Any) -> subprocess.Popen[bytes]:
        code = "import time; time.sleep(120)"
        proc = _REAL_POPEN([sys.executable, "-c", code], **kwargs)
        started.append(proc)
        return proc

    monkeypatch.setattr(subprocess, "Popen", slow_git)
    try:
        with pytest.raises(subprocess.TimeoutExpired):
            run_git(DISCOVERY, cwd=tmp_path, hooks_dir=tmp_path / "hooks", timeout_s=1.0)
        assert len(started) == 1
        assert started[0].poll() is not None  # ended and reaped before run_git returned
    finally:
        for proc in started:
            stop(proc)  # type: ignore[arg-type]
