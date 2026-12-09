"""A relative data-home path (STO-344, and the relative-redirect clause of CFG-053).

Absolute paths are built from ``tmp_path``: a literal ``/x`` is relative on Windows. Relative
values are literals such as ``rel/home``. TOML paths are written as literal strings, because a
Windows backslash is an escape in a basic string.
"""

from __future__ import annotations

import importlib.util
import ntpath
import os
import subprocess
import sys
from pathlib import Path, PureWindowsPath
from types import SimpleNamespace

import pytest

from retrellysrag.config import process
from retrellysrag.config.process import (
    ProcessSettings,
    default_data_home,
    resolve_process_settings,
)
from retrellysrag.storage.registry import SqliteRegistry
from tests.support.db_fixtures import config_service

WINDOWS = sys.platform == "win32"
REPO = Path(__file__).resolve().parents[2]
DATA_HOME_SCRIPT = REPO / "plugin" / "bin" / "_data_home.py"
VALUE = "relative-home-value-x"


def _env(home: Path, **extra: str) -> dict[str, str]:
    """The reference environment: only what the platform default reads, plus the case."""
    env = {"LOCALAPPDATA": str(home / "AppData" / "Local")} if WINDOWS else {}
    env.update(extra)
    return env


def _resolve(
    home: Path,
    env: dict[str, str],
    args: dict[str, object] | None = None,
    **kwargs: object,
) -> ProcessSettings:
    return resolve_process_settings(
        args or {},
        env,
        role="cli",
        platform=sys.platform,
        home=home,
        **kwargs,  # type: ignore[arg-type]
    )


def _default_dir(home: Path, env: dict[str, str]) -> Path:
    return default_data_home(sys.platform, env, home)


def _write_redirect(default_dir: Path, target: str) -> None:
    default_dir.mkdir(parents=True, exist_ok=True)
    (default_dir / "config.toml").write_text(f"[data]\nhome = '{target}'\n", encoding="utf-8")


def _fake_home(tmp_path: Path) -> Path:
    home = tmp_path / "user home é"
    home.mkdir()
    return home


def _codes(settings: ProcessSettings) -> list[str]:
    return [n.code for n in settings.notices]


def test_relative_argument_resolved_once_at_start__STO_344(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    home = _fake_home(tmp_path)
    first, second = tmp_path / "first é", tmp_path / "second"
    first.mkdir()
    second.mkdir()
    monkeypatch.chdir(first)
    settings = _resolve(home, _env(home), {"data_home": "rel/home"})
    assert settings.data_home == first / "rel" / "home"
    assert settings.data_home_source == "argument"
    assert settings.data_home is not None and settings.data_home.is_absolute()

    monkeypatch.chdir(second)
    assert settings.data_home == first / "rel" / "home"  # kept for the life of the process
    registry = SqliteRegistry(settings, config_service(first / "rel" / "home"))
    assert (first / "rel" / "home" / "registry.db").exists()
    assert not list(second.iterdir())  # nothing created under the new working directory
    assert registry.data_home == first / "rel" / "home"

    # An explicit working directory, and a lexical normalisation of `..`.
    explicit = _resolve(home, _env(home), {"data_home": "rel/../home"}, cwd=first)
    assert explicit.data_home == first / "home"
    assert explicit.data_home_source == "argument"


def test_tilde_expanded_in_every_source__STO_344(tmp_path: Path) -> None:
    home = _fake_home(tmp_path)
    env = _env(home)
    assert _resolve(home, env, {"data_home": "~/dh"}).data_home == home / "dh"
    assert _resolve(home, {**env, "RETRELLYSRAG_HOME": "~/dh"}).data_home == home / "dh"
    assert _resolve(home, env, {"data_home": "~"}).data_home == home
    default_dir = _default_dir(home, env)
    _write_redirect(default_dir, "~/dh")
    redirected = _resolve(home, env)
    assert (redirected.data_home, redirected.data_home_source) == (home / "dh", "redirect")
    assert redirected.notices == ()

    backslash = _resolve(home, {**env, "RETRELLYSRAG_HOME": "~\\dh"})
    if WINDOWS:
        assert backslash.data_home == home / "dh"
        assert process.expand_home("~\\dh", home) == str(home / "dh")
    else:  # on POSIX `~\dh` is one relative name, so the variable is ignored
        assert _codes(backslash) == ["CFG_ENV_INVALID"]
        assert process.expand_home("~\\dh", home) == "~\\dh"

    other = _resolve(home, {**env, "RETRELLYSRAG_HOME": "~other/dh"})
    assert _codes(other) == ["CFG_ENV_INVALID"]
    assert (other.data_home, other.data_home_source) == (home / "dh", "redirect")  # next source
    assert process.expand_home("~other/dh", home) == "~other/dh"
    assert process.expand_home("~//dh", home) == str(
        home / "dh"
    )  # extra separators stay inside home


def test_relative_variable_ignored_with_notice__STO_344(tmp_path: Path) -> None:
    home = _fake_home(tmp_path)
    env = _env(home, RETRELLYSRAG_HOME=VALUE)
    target = tmp_path / "redirect target"
    _write_redirect(_default_dir(home, env), str(target))
    settings = _resolve(home, env)
    assert (settings.data_home, settings.data_home_source) == (target, "redirect")
    assert _codes(settings) == ["CFG_ENV_INVALID"]
    message = settings.notices[0].message
    assert "RETRELLYSRAG_HOME" in message and VALUE not in message

    (_default_dir(home, env) / "config.toml").unlink()  # no redirect: the default applies
    fallback = _resolve(home, env)
    assert (fallback.data_home, fallback.data_home_source) == (_default_dir(home, env), "default")
    assert _codes(fallback) == ["CFG_ENV_INVALID"]


def test_relative_redirect_ignored_with_notice__STO_344__CFG_053(tmp_path: Path) -> None:
    home = _fake_home(tmp_path)
    env = _env(home)
    default_dir = _default_dir(home, env)
    _write_redirect(default_dir, "rel/dir")
    settings = _resolve(home, env)
    assert (settings.data_home, settings.data_home_source) == (default_dir, "default")
    assert _codes(settings) == ["CFG_KEY_IGNORED"]
    notice = settings.notices[0]
    assert "data.home" in notice.message
    assert "user" in notice.message
    assert "invalid_value" in notice.message
    assert "rel/dir" not in notice.message

    both = _resolve(home, {**env, "RETRELLYSRAG_HOME": VALUE})
    assert (both.data_home, both.data_home_source) == (default_dir, "default")
    assert sorted(_codes(both)) == ["CFG_ENV_INVALID", "CFG_KEY_IGNORED"]


def test_rooted_windows_path_without_drive_is_relative__STO_344(tmp_path: Path) -> None:
    home = _fake_home(tmp_path)
    if WINDOWS:
        settings = _resolve(home, _env(home, RETRELLYSRAG_HOME="\\rooted\\dir"))
    else:
        settings = _resolve(home, _env(home, RETRELLYSRAG_HOME="rooted/dir"))
    assert _codes(settings) == ["CFG_ENV_INVALID"]
    assert settings.data_home_source == "default"
    absolute = _resolve(home, _env(home, RETRELLYSRAG_HOME=str(tmp_path / "abs")))
    assert absolute.data_home == tmp_path / "abs"
    assert absolute.notices == ()


def test_drive_relative_argument_resolved__STO_344(tmp_path: Path) -> None:
    """A Windows drive-relative `--data-home` (`C:dir`: a drive, no root) from a working
    directory on another drive is resolved against that drive's working directory, as
    `os.path.abspath` does, so the kept path is absolute (R2-F3)."""
    # Windows rules on every system: `ntpath`, with the per-drive working directory faked.
    per_drive = {"C:": "C:\\per drive é"}

    def fake_abspath(value: str) -> str:
        drive, rest = ntpath.splitdrive(value)
        assert not ntpath.isabs(value) and drive.upper() in per_drive
        return ntpath.normpath(ntpath.join(per_drive[drive.upper()], rest))

    nt = SimpleNamespace(
        join=ntpath.join, normpath=ntpath.normpath, isabs=ntpath.isabs, abspath=fake_abspath
    )
    other_drive = process._join_relative("C:dir", "D:\\work", nt)
    assert other_drive == "C:\\per drive é\\dir"
    assert PureWindowsPath(other_drive).is_absolute()
    assert process._join_relative("C:dir", "C:\\work", nt) == "C:\\work\\dir"
    assert process._join_relative("\\rooted", "D:\\work", nt) == "D:\\rooted"
    assert process._join_relative("rel\\..\\x", "D:\\work", nt) == "D:\\work\\x"

    # The real platform.
    home = _fake_home(tmp_path)
    if WINDOWS:
        drive = PureWindowsPath(tmp_path).drive.upper()
        other = "Q:" if drive != "Q:" else "R:"
        settings = _resolve(home, _env(home), {"data_home": f"{other}dir"}, cwd=tmp_path)
        assert settings.data_home is not None and settings.data_home.is_absolute()
        assert settings.data_home.drive.upper() == other
        assert settings.data_home.name == "dir"
        same = _resolve(home, _env(home), {"data_home": f"{drive}dir"}, cwd=tmp_path)
        assert same.data_home == tmp_path / "dir"
    else:
        settings = _resolve(home, _env(home), {"data_home": "C:dir"}, cwd=tmp_path)
        assert settings.data_home == tmp_path / "C:dir"  # an ordinary relative name on POSIX
        assert settings.data_home_source == "argument"


# --- The launcher helper and the hook mode --------------------------------------------------


def _run_helper(
    home: Path, env_extra: dict[str, str], *flags: str
) -> subprocess.CompletedProcess[bytes]:
    env = {"HOME": str(home), "USERPROFILE": str(home), **env_extra}
    if WINDOWS:
        for name in ("SYSTEMROOT", "TEMP", "TMP"):
            if name in os.environ:
                env[name] = os.environ[name]
    return subprocess.run(
        [sys.executable, "-I", str(DATA_HOME_SCRIPT), *flags],
        env=env,
        capture_output=True,
        timeout=60,
        check=False,
    )


def _run_inline(
    monkeypatch: pytest.MonkeyPatch,
    capsysbinary: pytest.CaptureFixture[bytes],
    home: Path,
    env_extra: dict[str, str],
    *flags: str,
) -> subprocess.CompletedProcess[bytes]:
    """The helper's `main`, run in this process on the same environment `_run_helper` gives a
    child: the same code path as the launcher's `python -I`, without the interpreter start."""
    env = {"HOME": str(home), "USERPROFILE": str(home), **env_extra}
    if WINDOWS:
        for name in ("SYSTEMROOT", "TEMP", "TMP"):
            if name in os.environ:
                env[name] = os.environ[name]
    monkeypatch.setattr(os, "environ", env)
    spec = importlib.util.spec_from_file_location("_data_home_under_test", DATA_HOME_SCRIPT)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    capsysbinary.readouterr()
    code = module.main(list(flags))
    out, err = capsysbinary.readouterr()
    return subprocess.CompletedProcess([], code, out, err)


def _printed(result: subprocess.CompletedProcess[bytes]) -> Path:
    assert result.returncode == 0, result.stderr
    text = result.stdout.decode("utf-8")
    assert text.endswith("\n") and text.count("\n") == 1
    return Path(text[:-1])


def test_launcher_helper_applies_the_relative_rules__STO_344(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsysbinary: pytest.CaptureFixture[bytes]
) -> None:
    """The first case is a real `python -I` launch (what the launcher runs); the rest call the
    same `main` in this process."""
    home = _fake_home(tmp_path)
    redirect_target = tmp_path / "redirect target"

    # A relative variable, with an absolute redirect.
    env = _env(home, RETRELLYSRAG_HOME=VALUE)
    _write_redirect(_default_dir(home, env), str(redirect_target))
    result = _run_helper(home, env)
    assert _printed(result) == redirect_target
    assert result.stderr.decode().strip() == "CFG_ENV_INVALID RETRELLYSRAG_HOME"
    assert VALUE.encode() not in result.stderr

    # A tilde variable.
    tilde = _run_inline(monkeypatch, capsysbinary, home, _env(home, RETRELLYSRAG_HOME="~/dh"))
    assert _printed(tilde) == home / "dh"
    assert tilde.stderr == b""

    # A relative redirect.
    plain_env = _env(home)
    _write_redirect(_default_dir(home, plain_env), "rel/dir")
    result = _run_inline(monkeypatch, capsysbinary, home, plain_env)
    assert _printed(result) == _default_dir(home, plain_env)
    assert result.stderr.decode().strip() == "CFG_KEY_IGNORED data.home invalid_value"
    assert b"rel/dir" not in result.stderr


def test_hook_reads_the_plugin_option_and_ignores_a_relative_one__STO_344(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsysbinary: pytest.CaptureFixture[bytes]
) -> None:
    """The first case is a real `python -I --hook` launch; the rest run `main` in this process."""
    home = _fake_home(tmp_path)
    option = tmp_path / "option dir é"
    redirect_target = tmp_path / "redirect target"
    env = _env(home)

    # An absolute option wins; RETRELLYSRAG_HOME is never read in hook mode.
    absolute = _run_helper(
        home,
        {**env, "CLAUDE_PLUGIN_OPTION_DATA_HOME": str(option), "RETRELLYSRAG_HOME": str(tmp_path)},
        "--hook",
    )
    assert _printed(absolute) == option
    assert absolute.stderr == b""

    only_redirect_var = _run_inline(
        monkeypatch, capsysbinary, home, {**env, "RETRELLYSRAG_HOME": str(tmp_path / "v")}, "--hook"
    )
    assert _printed(only_redirect_var) == _default_dir(home, env)

    # A relative option is ignored with its notice; the redirect, then the default, apply.
    relative = _run_inline(
        monkeypatch, capsysbinary, home, {**env, "CLAUDE_PLUGIN_OPTION_DATA_HOME": VALUE}, "--hook"
    )
    assert _printed(relative) == _default_dir(home, env)
    assert relative.stderr.decode().strip() == "CFG_ENV_INVALID CLAUDE_PLUGIN_OPTION_DATA_HOME"
    assert VALUE.encode() not in relative.stderr

    _write_redirect(_default_dir(home, env), str(redirect_target))
    with_redirect = _run_inline(
        monkeypatch, capsysbinary, home, {**env, "CLAUDE_PLUGIN_OPTION_DATA_HOME": VALUE}, "--hook"
    )
    assert _printed(with_redirect) == redirect_target

    # An empty option is unset (CFG-051); a tilde option expands.
    empty = _run_inline(
        monkeypatch, capsysbinary, home, {**env, "CLAUDE_PLUGIN_OPTION_DATA_HOME": ""}, "--hook"
    )
    assert _printed(empty) == redirect_target
    assert empty.stderr == b""
    tilde = _run_inline(
        monkeypatch, capsysbinary, home, {**env, "CLAUDE_PLUGIN_OPTION_DATA_HOME": "~/dh"}, "--hook"
    )
    assert _printed(tilde) == home / "dh"

    # Launcher mode never reads the plugin option.
    launcher = _run_inline(
        monkeypatch, capsysbinary, home, {**env, "CLAUDE_PLUGIN_OPTION_DATA_HOME": str(option)}
    )
    assert _printed(launcher) == redirect_target


@pytest.mark.parametrize(
    "case",
    [
        "relative_variable",
        "relative_variable_with_redirect",
        "tilde_variable",
        "tilde_alone",
        "other_user_tilde",
        "relative_redirect",
        "tilde_redirect",
        "relative_both",
        "absolute_variable",
        "rooted_no_drive",
        "drive_relative_variable",
        "drive_relative_redirect",
    ],
)
def test_helper_and_process_settings_agree__STO_344(
    tmp_path: Path,
    case: str,
    monkeypatch: pytest.MonkeyPatch,
    capsysbinary: pytest.CaptureFixture[bytes],
) -> None:
    home = _fake_home(tmp_path)
    env = _env(home)
    absolute = str(tmp_path / "abs target é")
    variable = {
        "relative_variable": VALUE,
        "relative_variable_with_redirect": VALUE,
        "tilde_variable": "~/dh",
        "tilde_alone": "~",
        "other_user_tilde": "~other/dh",
        "relative_both": VALUE,
        "absolute_variable": absolute,
        "rooted_no_drive": "\\rooted\\dir" if WINDOWS else "rooted/dir",
        "drive_relative_variable": "C:dir",
    }.get(case)
    redirect = {
        "relative_variable_with_redirect": absolute + "-redirect",
        "relative_redirect": "rel/dir",
        "tilde_redirect": "~/dh",
        "relative_both": "rel/dir",
        "drive_relative_redirect": "C:dir",
    }.get(case)
    if variable is not None:
        env["RETRELLYSRAG_HOME"] = variable
    if redirect is not None:
        _write_redirect(_default_dir(home, env), redirect)
    expected = _resolve(home, env)
    assert expected.data_home is not None and expected.data_home.is_absolute()
    assert _printed(_run_inline(monkeypatch, capsysbinary, home, env)) == expected.data_home
