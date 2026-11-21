"""The plugin launcher and the ``runtime/`` lock (PLG-032, PLG-033, STO-010, STO-011).

The launcher is a POSIX shell script. Each test runs it with ``bash`` and a fake ``uv`` (a
Python script behind a two-line shell wrapper) installed in a fake home, with ``PATH`` set to
``/usr/bin:/bin``, so the real ``uv`` is never run. On Windows the script runs under Git Bash.
Every path that reaches a process holds a space and a non-ASCII character (macOS audit T5).
"""

from __future__ import annotations

import json
import os
import shutil
import stat
import subprocess
import sys
import tomllib
from pathlib import Path

import pytest

from retrellysrag.config.process import resolve_process_settings

REPO = Path(__file__).resolve().parents[2]
PLUGIN = REPO / "plugin"
LAUNCHER = PLUGIN / "bin" / "retrellys"
DATA_HOME_SCRIPT = PLUGIN / "bin" / "_data_home.py"
RUNTIME = PLUGIN / "runtime"
FAKE_UV = Path(__file__).resolve().parent / "fake_uv.py"
WINDOWS = sys.platform == "win32"
BASH = shutil.which("bash")

pytestmark = pytest.mark.skipif(
    BASH is None, reason="the launcher needs bash (Git Bash on Windows)"
)

URL = "https://docs.astral.sh/uv/"


def _posix(path: Path) -> str:
    return path.as_posix()


def _install_fake_uv(directory: Path, name: str = "uv") -> Path:
    """Write the fake ``uv`` wrapper into ``directory`` (created) and return its path."""
    directory.mkdir(parents=True, exist_ok=True)
    target = directory / name
    target.write_text(
        f"#!/bin/sh\nexec '{_posix(Path(sys.executable))}' '{_posix(FAKE_UV)}' \"$@\"\n",
        encoding="utf-8",
    )
    target.chmod(0o755)
    return target


class Sandbox:
    """A fake user home with the fake ``uv`` in ``.local/bin`` and a minimal environment."""

    def __init__(self, tmp_path: Path, *, with_uv: bool = True) -> None:
        self.home = tmp_path / "user home é"
        self.home.mkdir(parents=True)
        self.record = tmp_path / "uv calls é.jsonl"
        if with_uv:
            _install_fake_uv(self.home / ".local" / "bin")

    def env(self, **extra: str) -> dict[str, str]:
        env = {
            "PATH": "/usr/bin:/bin",
            "HOME": str(self.home),
            "USERPROFILE": str(self.home),
            "FAKE_UV_RECORD": str(self.record),
        }
        if WINDOWS:
            env["LOCALAPPDATA"] = str(self.home / "AppData" / "Local")
            for name in ("SYSTEMROOT", "TEMP", "TMP"):
                if name in os.environ:
                    env[name] = os.environ[name]
        env.update(extra)
        return env

    def run(
        self, *args: str, launcher: Path = LAUNCHER, **extra: str
    ) -> subprocess.CompletedProcess[str]:
        assert BASH is not None
        return subprocess.run(
            [BASH, str(launcher), *args],
            env=self.env(**extra),
            capture_output=True,
            encoding="utf-8",
            timeout=60,
            check=False,
        )

    def calls(self) -> list[dict[str, object]]:
        if not self.record.exists():
            return []
        lines = self.record.read_text(encoding="utf-8").splitlines()
        return [json.loads(line) for line in lines]

    def final_call(self) -> dict[str, object]:
        """The one ``uv run ... retrellys`` call (the last one recorded)."""
        calls = [c for c in self.calls() if "--no-project" not in c["argv"]]  # type: ignore[operator]
        assert len(calls) == 1, calls
        return calls[0]


def _same_path(recorded: object, expected: Path) -> bool:
    assert isinstance(recorded, str)
    return os.path.realpath(recorded) == os.path.realpath(expected)


# --- PLG-032: the command line and the lock ----------------------------------------------


def test_launcher_command_line__PLG_032(tmp_path: Path) -> None:
    box = Sandbox(tmp_path)
    plugin_data = tmp_path / "plugin data é"
    result = box.run(
        "mcp",
        "--toolsets",
        "query",
        "with space",
        "é c",
        "",
        RETRELLYSRAG_PLUGIN_DATA=str(plugin_data),
    )
    assert result.returncode == 0, result.stderr
    assert result.stdout == ""
    argv = box.final_call()["argv"]
    assert isinstance(argv, list)
    assert argv[:5] == ["run", "--locked", "--managed-python", "--no-build", "--project"]
    assert _same_path(argv[5], RUNTIME)
    assert argv[6:] == ["retrellys", "mcp", "--toolsets", "query", "with space", "é c", ""]


def test_launcher_clears_conflicting_python_preference__PLG_032(tmp_path: Path) -> None:
    # uv refuses --managed-python together with UV_PYTHON_PREFERENCE from the environment.
    box = Sandbox(tmp_path)
    result = box.run(
        "doctor",
        RETRELLYSRAG_PLUGIN_DATA=str(tmp_path / "p"),
        UV_PYTHON_PREFERENCE="system",
    )
    assert result.returncode == 0, result.stderr
    assert box.final_call()["preference"] is None


def test_launcher_data_home_path_clears_python_preference__PLG_032__PLG_033(
    tmp_path: Path, data_home: Path
) -> None:
    # R4-F1: a command run through the Bash tool has neither plugin variable, so the launcher
    # asks uv for the data home first, with --managed-python. uv refuses that flag together
    # with UV_PYTHON_PREFERENCE (CI sets it for every job), so it must be cleared before that
    # call, not only before the final one.
    box = Sandbox(tmp_path)
    result = box.run(
        "doctor",
        RETRELLYSRAG_HOME=str(data_home),
        UV_PYTHON_PREFERENCE="only-managed",
        UV_NO_MANAGED_PYTHON="1",
    )
    assert result.returncode == 0, result.stderr
    assert _venv_of(box) == data_home / "cache" / "venv"
    for call in box.calls():
        assert call["preference"] is None, call
        assert "UV_NO_MANAGED_PYTHON" not in call["uv_env"], call  # type: ignore[operator]


@pytest.mark.parametrize("branch", ["plugin_variable", "data_home"])
def test_launcher_clears_uv_variables_it_decides_itself__PLG_032(
    tmp_path: Path, data_home: Path, branch: str
) -> None:
    # R4-F2 and R4-F13: the launcher picks the interpreter (managed only) and the sync mode
    # (--locked) itself, so a user's UV_PYTHON (a system interpreter), UV_NO_SYNC or UV_FROZEN
    # must reach neither uv call.
    box = Sandbox(tmp_path)
    where = (
        {"RETRELLYSRAG_PLUGIN_DATA": str(tmp_path / "p")}
        if branch == "plugin_variable"
        else {"RETRELLYSRAG_HOME": str(data_home)}
    )
    result = box.run(
        "doctor",
        UV_PYTHON="/usr/bin/python3",
        UV_NO_SYNC="1",
        UV_FROZEN="1",
        UV_NO_MANAGED_PYTHON="1",
        UV_PYTHON_PREFERENCE="system",
        **where,
    )
    assert result.returncode == 0, result.stderr
    calls = box.calls()
    assert calls
    for call in calls:
        uv_env = call["uv_env"]
        assert isinstance(uv_env, dict)
        assert set(uv_env) <= {"UV_PROJECT_ENVIRONMENT"}, call


def test_launcher_exit_code_is_uv_exit_code__PLG_032(tmp_path: Path) -> None:
    box = Sandbox(tmp_path)
    result = box.run("doctor", RETRELLYSRAG_PLUGIN_DATA=str(tmp_path / "p"), FAKE_UV_EXIT="7")
    assert result.returncode == 7


def test_launcher_is_executable_shell_script__PLG_032() -> None:
    first_line = LAUNCHER.read_text(encoding="utf-8").splitlines()[0]
    assert first_line == "#!/bin/sh"
    if WINDOWS:
        pytest.skip("Windows has no executable bit; git records the mode (0755) on checkout")
    mode = stat.S_IMODE(LAUNCHER.stat().st_mode)
    assert mode == 0o755


def test_runtime_pyproject_pins_package_version_and_extras__PLG_032() -> None:
    root = tomllib.loads((REPO / "pyproject.toml").read_text(encoding="utf-8"))
    runtime = tomllib.loads((RUNTIME / "pyproject.toml").read_text(encoding="utf-8"))
    project, root_project = runtime["project"], root["project"]
    assert project["name"] == "retrellysrag-runtime"
    assert project["requires-python"] == ">=3.12,<3.14"
    assert project["requires-python"] == root_project["requires-python"]
    assert project["dependencies"] == [f"retrellysrag=={root_project['version']}"]
    assert set(project.get("optional-dependencies", {})) == set(
        root_project.get("optional-dependencies", {})
    )
    assert runtime["tool"]["uv"]["package"] is False
    assert runtime["tool"]["uv"]["exclude-newer"] == root["tool"]["uv"]["exclude-newer"]
    # M0 fallback: the package is a wheel found in plugin/runtime/wheels (uv refuses a path
    # source under --no-build). M1 drops this for the PyPI release (D-047).
    assert runtime["tool"]["uv"]["find-links"] == ["wheels"]


def test_runtime_lock_third_party_hashed_first_party_wheel_is_the_named_exception__PLG_032() -> (
    None
):
    # R4-F5: uv records the find-links wheel of the package by path, with no hash, so `--locked`
    # does not pin its content in M0 (owner decision; M1 installs the PyPI release, D-047). Every
    # other package carries hashes, and that wheel is the only package that is not from PyPI.
    lock = tomllib.loads((RUNTIME / "uv.lock").read_text(encoding="utf-8"))
    packages = {p["name"]: p for p in lock["package"]}
    local = [n for n, p in packages.items() if p.get("source", {}).get("registry") == "wheels"]
    assert local == ["retrellysrag"]
    assert all("hash" not in w for w in packages["retrellysrag"]["wheels"])
    assert "retrellysrag-runtime" in packages
    assert "retrellysrag" in packages
    runtime_deps = {d["name"] for d in packages["retrellysrag-runtime"]["dependencies"]}
    assert "retrellysrag" in runtime_deps
    # Every locked third-party package carries a SHA-256 hash (SEC-300).
    third_party = [
        p
        for name, p in packages.items()
        if name not in {"retrellysrag", "retrellysrag-runtime"}
        and "registry" in p.get("source", {})
    ]
    assert third_party
    for package in third_party:
        files = [*package.get("wheels", []), *([package["sdist"]] if "sdist" in package else [])]
        assert files, package["name"]
        assert all(f["hash"].startswith("sha256:") for f in files), package["name"]
        assert package.get("wheels"), package["name"]


# --- PLG-032, audit T4: finding uv ------------------------------------------------------


def test_launcher_finds_uv_on_minimal_path__PLG_032(tmp_path: Path) -> None:
    # PATH is /usr/bin:/bin, uv is only in <fake home>/.local/bin.
    box = Sandbox(tmp_path)
    result = box.run("--help", RETRELLYSRAG_PLUGIN_DATA=str(tmp_path / "p"))
    assert result.returncode == 0, result.stderr
    assert len(box.calls()) == 1


@pytest.mark.parametrize(
    ("relative", "variable"),
    [
        (".cargo/bin/uv", None),
        ("xdg bin é/uv", "XDG_BIN_HOME"),
        (".local/bin/uv.exe", None),
    ],
)
def test_launcher_finds_uv_in_standard_locations__PLG_032(
    tmp_path: Path, relative: str, variable: str | None
) -> None:
    box = Sandbox(tmp_path, with_uv=False)
    location = box.home / relative
    _install_fake_uv(location.parent, location.name)
    extra = {variable: str(location.parent)} if variable else {}
    result = box.run("--help", RETRELLYSRAG_PLUGIN_DATA=str(tmp_path / "p"), **extra)
    assert result.returncode == 0, result.stderr
    assert len(box.calls()) == 1


def test_launcher_prefers_uv_on_path__PLG_032(tmp_path: Path) -> None:
    box = Sandbox(tmp_path)  # a fake in .local/bin that must lose to the one on PATH
    on_path = tmp_path / "bin on path"
    _install_fake_uv(on_path)
    marker = tmp_path / "from-path"
    (on_path / "uv").write_text(
        f"#!/bin/sh\n: > '{_posix(marker)}'\nexit 0\n",
        encoding="utf-8",
    )
    result = box.run(
        "--help",
        RETRELLYSRAG_PLUGIN_DATA=str(tmp_path / "p"),
        PATH=f"{_posix(on_path)}:/usr/bin:/bin",
    )
    assert result.returncode == 0, result.stderr
    assert marker.exists()
    assert box.calls() == []


def test_launcher_without_uv_prints_one_line_and_exits_1__PLG_032(tmp_path: Path) -> None:
    box = Sandbox(tmp_path, with_uv=False)
    # The system locations (/opt/homebrew/bin, /usr/local/bin) may hold a real uv on a
    # developer machine. Run a copy of the launcher with that one list emptied.
    plugin = tmp_path / "plugin copy é"
    (plugin / "bin").mkdir(parents=True)
    text = LAUNCHER.read_text(encoding="utf-8")
    marker = 'system_dirs="/opt/homebrew/bin /usr/local/bin"'
    assert marker in text.splitlines()
    copy = plugin / "bin" / "retrellys"
    copy.write_text(text.replace(marker, 'system_dirs=""'), encoding="utf-8", newline="\n")
    copy.chmod(0o755)
    shutil.copy(DATA_HOME_SCRIPT, plugin / "bin" / "_data_home.py")
    result = box.run("--help", launcher=copy, RETRELLYSRAG_PLUGIN_DATA=str(tmp_path / "p"))
    assert result.returncode == 1
    assert result.stdout == ""
    lines = result.stderr.splitlines()
    assert len(lines) == 1
    assert URL in lines[0]
    assert box.calls() == []


# --- PLG-033: the environment directory --------------------------------------------------


def _venv_of(box: Sandbox) -> Path:
    env = box.final_call()["env"]
    assert isinstance(env, str)
    return Path(env)


def test_launcher_environment_directory__PLG_033(tmp_path: Path) -> None:
    plugin_dir = tmp_path / "plugin dir é"
    claude_dir = tmp_path / "claude dir é"

    # RETRELLYSRAG_PLUGIN_DATA wins over CLAUDE_PLUGIN_DATA.
    box = Sandbox(tmp_path / "a")
    box.run(
        "x",
        RETRELLYSRAG_PLUGIN_DATA=str(plugin_dir),
        CLAUDE_PLUGIN_DATA=str(claude_dir),
    )
    assert _venv_of(box) == plugin_dir / "venv"

    # Only CLAUDE_PLUGIN_DATA.
    box = Sandbox(tmp_path / "b")
    box.run("x", CLAUDE_PLUGIN_DATA=str(claude_dir))
    assert _venv_of(box) == claude_dir / "venv"

    # An empty RETRELLYSRAG_PLUGIN_DATA falls through to CLAUDE_PLUGIN_DATA.
    box = Sandbox(tmp_path / "c")
    box.run("x", RETRELLYSRAG_PLUGIN_DATA="", CLAUDE_PLUGIN_DATA=str(claude_dir))
    assert _venv_of(box) == claude_dir / "venv"

    # Both empty fall through to the data home's cache.
    box = Sandbox(tmp_path / "d")
    data_home = tmp_path / "d" / "data home é"
    box.run(
        "x",
        RETRELLYSRAG_PLUGIN_DATA="",
        CLAUDE_PLUGIN_DATA="",
        RETRELLYSRAG_HOME=str(data_home),
    )
    assert _venv_of(box) == data_home / "cache" / "venv"


def test_launcher_environment_is_exported_not_inherited__PLG_033(tmp_path: Path) -> None:
    box = Sandbox(tmp_path)
    box.run(
        "x",
        RETRELLYSRAG_PLUGIN_DATA=str(tmp_path / "p é"),
        UV_PROJECT_ENVIRONMENT=str(tmp_path / "other"),
    )
    assert _venv_of(box) == tmp_path / "p é" / "venv"


def test_launcher_cache_venv_from_data_home_variable__PLG_033__STO_011(
    tmp_path: Path, data_home: Path
) -> None:
    box = Sandbox(tmp_path)
    result = box.run("x", RETRELLYSRAG_HOME=str(data_home))
    assert result.returncode == 0, result.stderr
    assert _venv_of(box) == data_home / "cache" / "venv"
    # The data home was asked for through uv, with the interpreter pinned (MST-051).
    asks = [c["argv"] for c in box.calls() if "--no-project" in c["argv"]]  # type: ignore[operator]
    assert len(asks) == 1
    ask = asks[0]
    assert isinstance(ask, list)
    assert ask[:5] == ["run", "--no-project", "--managed-python", "--python", ">=3.12,<3.14"]
    assert ask[5:7] == ["python", "-I"]


def test_launcher_cache_venv_from_redirect__PLG_033__STO_011(tmp_path: Path) -> None:
    box = Sandbox(tmp_path)
    settings = resolve_process_settings(
        {}, _reference_env(box.home), role="cli", platform=sys.platform, home=box.home
    )
    default_home = settings.default_config_path.parent
    target = tmp_path / "redirected home é"
    default_home.mkdir(parents=True)
    (default_home / "config.toml").write_text(f"[data]\nhome = '{target}'\n", encoding="utf-8")
    result = box.run("x")
    assert result.returncode == 0, result.stderr
    assert _venv_of(box) == target / "cache" / "venv"


def test_launcher_cache_venv_from_default_data_home__PLG_033__STO_010(tmp_path: Path) -> None:
    box = Sandbox(tmp_path)
    settings = resolve_process_settings(
        {}, _reference_env(box.home), role="cli", platform=sys.platform, home=box.home
    )
    assert settings.data_home is not None
    result = box.run("x")
    assert result.returncode == 0, result.stderr
    assert _venv_of(box) == settings.data_home / "cache" / "venv"


def test_launcher_unreadable_redirect_file_stops_with_one_line__PLG_033__STO_011(
    tmp_path: Path,
) -> None:
    # CFG-113: an unparseable file at the default location, no argument or variable: the data
    # home is unknown, so the launcher builds nothing and says why in one line.
    box = Sandbox(tmp_path)
    settings = resolve_process_settings(
        {}, _reference_env(box.home), role="cli", platform=sys.platform, home=box.home
    )
    default_home = settings.default_config_path.parent
    default_home.mkdir(parents=True)
    (default_home / "config.toml").write_text("[data\nhome = ", encoding="utf-8")
    result = box.run("x")
    assert result.returncode == 1
    assert result.stdout == ""
    assert len(result.stderr.splitlines()) == 1
    assert [c for c in box.calls() if "--no-project" not in c["argv"]] == []  # type: ignore[operator]


# --- _data_home.py agrees with resolve_process_settings (STO-010, STO-011) ----------------


def _reference_env(home: Path, **extra: str) -> dict[str, str]:
    env = {"LOCALAPPDATA": str(home / "AppData" / "Local")} if WINDOWS else {}
    env.update(extra)
    return env


def _run_data_home(home: Path, env_extra: dict[str, str]) -> subprocess.CompletedProcess[bytes]:
    env = {"HOME": str(home), "USERPROFILE": str(home), **env_extra}
    if WINDOWS:
        for name in ("SYSTEMROOT", "TEMP", "TMP"):
            if name in os.environ:
                env[name] = os.environ[name]
    return subprocess.run(
        [sys.executable, "-I", str(DATA_HOME_SCRIPT)],
        env=env,
        capture_output=True,
        timeout=60,
        check=False,
    )


def _default_home_of(home: Path, env: dict[str, str]) -> Path:
    settings = resolve_process_settings({}, env, role="cli", platform=sys.platform, home=home)
    return settings.default_config_path.parent


@pytest.mark.parametrize(
    "case",
    [
        "default",
        "variable",
        "variable_empty",
        "redirect",
        "redirect_with_bom",
        "redirect_empty_value",
        "redirect_no_key",
        "variable_beats_redirect",
        "xdg_absolute",
        "xdg_relative",
        "xdg_empty",
        "unparseable_redirect",
        "unparseable_redirect_but_variable",
    ],
)
def test_data_home_script_agrees_with_process_settings__STO_010__STO_011(
    tmp_path: Path, case: str
) -> None:
    home = tmp_path / "user home é"
    home.mkdir()
    env: dict[str, str] = _reference_env(home)
    where = tmp_path / "target é"
    if case == "variable":
        env["RETRELLYSRAG_HOME"] = str(where)
    elif case == "variable_empty":
        env["RETRELLYSRAG_HOME"] = ""
    elif case == "variable_beats_redirect":
        env["RETRELLYSRAG_HOME"] = str(where)
    elif case == "xdg_absolute":
        env["XDG_DATA_HOME"] = str(tmp_path / "xdg é") if not WINDOWS else "/xdg"
    elif case == "xdg_relative":
        env["XDG_DATA_HOME"] = "relative/xdg"
    elif case == "xdg_empty":
        env["XDG_DATA_HOME"] = ""
    default_home = _default_home_of(home, env)
    config = default_home / "config.toml"
    redirect_cases = {
        "redirect": ("[data]\nhome = '{t}'\n", "utf-8"),
        "redirect_with_bom": ("[data]\nhome = '{t}'\n", "utf-8-sig"),
        "redirect_empty_value": ('[data]\nhome = ""\n', "utf-8"),
        "redirect_no_key": ("[data.tmp]\nmax_age_hours = 3\n", "utf-8"),
        "variable_beats_redirect": ("[data]\nhome = '{t}x'\n", "utf-8"),
        "variable_empty": ("[data]\nhome = '{t}'\n", "utf-8"),
        "unparseable_redirect": ("[data\nhome = ", "utf-8"),
        "unparseable_redirect_but_variable": ("[data\nhome = ", "utf-8"),
    }
    if case in redirect_cases:
        body, encoding = redirect_cases[case]
        default_home.mkdir(parents=True)
        config.write_text(body.replace("{t}", str(where)), encoding=encoding)
    if case == "unparseable_redirect_but_variable":
        env["RETRELLYSRAG_HOME"] = str(where)

    expected = resolve_process_settings({}, env, role="cli", platform=sys.platform, home=home)
    result = _run_data_home(home, env)
    if expected.data_home is None:
        assert result.returncode != 0
        assert result.stdout == b""
        return
    assert result.returncode == 0, result.stderr
    printed = result.stdout.decode("utf-8")
    assert printed.endswith("\n") and printed.count("\n") == 1
    assert Path(printed[:-1]) == expected.data_home


def test_data_home_script_is_stdlib_only__STO_011() -> None:
    import ast

    tree = ast.parse(DATA_HOME_SCRIPT.read_text(encoding="utf-8"))
    imported = set()
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            imported.update(a.name.split(".")[0] for a in node.names)
        elif isinstance(node, ast.ImportFrom) and node.module:
            imported.add(node.module.split(".")[0])
    assert imported <= set(sys.stdlib_module_names)
    assert "retrellysrag" not in imported


# --- Real environment (CI only, after asking the owner) ----------------------------------


@pytest.mark.slow
@pytest.mark.network
@pytest.mark.timeout(3600)
def test_launcher_end_to_end__PLG_032__PLG_033(tmp_path: Path) -> None:
    """The real uv builds the real environment under ``RETRELLYSRAG_PLUGIN_DATA/venv``.

    Needs the command-line entry (Task 24), a network and the disk of one environment (about
    the size of the root ``.venv``). Run in CI, or locally after asking the owner. The package
    is a wheel of this checkout, built into the git-ignored ``plugin/runtime/wheels`` first (the
    M0 fallback: uv refuses a path source under ``--no-build``).
    """
    assert BASH is not None
    uv = shutil.which("uv")
    assert uv is not None, "the end-to-end test needs the real uv"
    subprocess.run(
        [uv, "build", "--wheel", "--out-dir", str(RUNTIME / "wheels")],
        cwd=REPO,
        check=True,
        capture_output=True,
        timeout=600,
    )
    plugin_data = tmp_path / "plugin data é"
    env = {
        name: value
        for name, value in os.environ.items()
        if not name.startswith(("RETRELLYSRAG_", "CLAUDE_", "UV_PROJECT"))
    }
    # A fresh uv cache: the version stays 0.1.0.dev0 through M0, and a shared cache (kept between
    # CI runs) may hold a wheel of an older checkout under that version. `uv cache clean` cannot
    # be used: the `uv run` that started pytest holds the shared cache's lock.
    env["UV_CACHE_DIR"] = str(tmp_path / "uv cache")
    env["RETRELLYSRAG_PLUGIN_DATA"] = str(plugin_data)
    env["RETRELLYSRAG_HOME"] = str(tmp_path / "data home é")
    result = subprocess.run(
        [BASH, str(LAUNCHER), "--help"],
        env=env,
        capture_output=True,
        encoding="utf-8",
        timeout=1800,
        check=False,
    )
    assert result.returncode == 0, result.stderr
    assert (plugin_data / "venv" / "pyvenv.cfg").is_file()


def test_end_to_end_test_has_a_timeout_for_ci__PLG_032() -> None:
    # R4-F14: CI runs `pytest -m "not manual"`, which replaces the -m of addopts, so the
    # end-to-end test runs on every leg. It builds a wheel and a whole environment; the default
    # 120 s of pytest-timeout would fire before its own subprocess limits (600 s and 1800 s).
    marks = [
        m for m in test_launcher_end_to_end__PLG_032__PLG_033.pytestmark if m.name == "timeout"
    ]
    assert marks, "the end-to-end launcher test needs its own @pytest.mark.timeout"
    assert marks[0].args[0] >= 1800 + 600
