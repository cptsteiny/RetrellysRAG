"""Tests for process settings and the data home (M0 plan Task 10; spec 12 section 4, STO-010,
STO-011, API-111).

Every test passes ``env``, ``platform`` and ``home`` itself and never reads the real user
environment or home directory.
"""

from __future__ import annotations

import ast
import re
import sys
from collections.abc import Mapping
from pathlib import Path

import pytest

from retrellysrag.config.process import (
    ALLOWED_VARIABLES,
    ProcessSettings,
    UsageError,
    default_data_home,
    resolve_process_settings,
)
from retrellysrag.config.registry import default_registry
from retrellysrag.config.service import ConfigService
from retrellysrag.model.errors import RagError
from retrellysrag.model.notices import NoticeLog
from retrellysrag.storage.paths import CacheSettings, cache_dir
from tests.support import repo_parse
from tests.support.spec_tables import CONFIG_SPEC, code_names, section_lines, table_rows

SRC = Path(__file__).resolve().parents[2] / "src"
FAKE_HOME = Path("/fake/home")
FAKE_LOCAL = {"LOCALAPPDATA": "C:/fake/AppData/Local"}


def _resolve(
    args: Mapping[str, object] | None = None,
    env: Mapping[str, str] | None = None,
    *,
    role: str = "server",
    platform: str = "linux",
    home: Path = FAKE_HOME,
) -> ProcessSettings:
    return resolve_process_settings(
        args or {},
        env or {},
        role=role,  # type: ignore[arg-type]
        platform=platform,
        home=home,
    )


def _default_home(platform: str = "linux", env: Mapping[str, str] | None = None) -> Path:
    return default_data_home(platform, env or {}, FAKE_HOME)


def _isolated(tmp_path: Path) -> tuple[Path, Path]:
    """A fake user home and the Linux default data home inside it (nothing created)."""
    home = tmp_path / "user home é"
    return home, home / ".local" / "share" / "retrellysrag"


def _write_redirect(default_home: Path, target: object, extra: str = "") -> None:
    default_home.mkdir(parents=True)
    (default_home / "config.toml").write_text(
        # A TOML literal string: Windows backslashes are not escapes there.
        f"[data]\nhome = '{target}'\n{extra}",
        encoding="utf-8",
    )


def _codes(settings: ProcessSettings) -> list[str]:
    return [n.code for n in settings.notices]


# --- The default data home (STO-010) ------------------------------------------------------


def test_default_data_home_per_platform__STO_010() -> None:
    local = "C:/fake/AppData/Local"
    assert default_data_home("win32", {"LOCALAPPDATA": local}, FAKE_HOME) == (
        Path(local) / "retrellysrag"
    )
    assert default_data_home("darwin", {}, FAKE_HOME) == (
        FAKE_HOME / "Library" / "Application Support" / "retrellysrag"
    )
    xdg = "/fake/xdg"
    assert default_data_home("linux", {"XDG_DATA_HOME": xdg}, FAKE_HOME) == (
        Path(xdg) / "retrellysrag"
    )
    assert default_data_home("linux", {}, FAKE_HOME) == (
        FAKE_HOME / ".local" / "share" / "retrellysrag"
    )


def test_default_data_home_unset_or_unusable_variables__STO_010() -> None:
    # An empty variable is unset; a relative XDG_DATA_HOME is not a location (XDG rule).
    for env in ({"XDG_DATA_HOME": ""}, {"XDG_DATA_HOME": "relative/dir"}):
        assert default_data_home("linux", env, FAKE_HOME) == (
            FAKE_HOME / ".local" / "share" / "retrellysrag"
        )
    assert default_data_home("win32", {}, FAKE_HOME) == (
        FAKE_HOME / "AppData" / "Local" / "retrellysrag"
    )
    assert default_data_home("win32", {"LOCALAPPDATA": ""}, FAKE_HOME) == (
        FAKE_HOME / "AppData" / "Local" / "retrellysrag"
    )


# --- Resolution order (STO-011) -----------------------------------------------------------


def test_data_home_resolution_order__STO_011(tmp_path: Path) -> None:
    home, default_home = _isolated(tmp_path)
    arg_dir, env_dir, redirect_dir = tmp_path / "a", tmp_path / "e", tmp_path / "r"
    _write_redirect(default_home, redirect_dir)

    both = _resolve({"data_home": str(arg_dir)}, {"RETRELLYSRAG_HOME": str(env_dir)}, home=home)
    assert (both.data_home, both.data_home_source) == (arg_dir, "argument")

    env_only = _resolve({}, {"RETRELLYSRAG_HOME": str(env_dir)}, home=home)
    assert (env_only.data_home, env_only.data_home_source) == (env_dir, "environment")

    redirect = _resolve(home=home)
    assert (redirect.data_home, redirect.data_home_source) == (redirect_dir, "redirect")

    (default_home / "config.toml").unlink()
    default = _resolve(home=home)
    assert (default.data_home, default.data_home_source) == (default_home, "default")
    assert default.default_config_path == default_home / "config.toml"


def test_default_location_not_read_when_overridden__STO_011(tmp_path: Path) -> None:
    home, default_home = _isolated(tmp_path)
    default_home.mkdir(parents=True)
    (default_home / "config.toml").write_bytes(b"not [valid toml")
    settings = _resolve({"data_home": str(tmp_path / "a")}, home=home)
    assert settings.data_home == tmp_path / "a"
    assert not [p for p in default_home.iterdir() if p.name != "config.toml"]


def test_redirect_with_empty_or_missing_value_is_the_default__STO_011(tmp_path: Path) -> None:
    home, default_home = _isolated(tmp_path)
    default_home.mkdir(parents=True)
    (default_home / "config.toml").write_text('[data]\nhome = ""\n', encoding="utf-8")
    assert _resolve(home=home).data_home_source == "default"
    (default_home / "config.toml").write_text("[data.tmp]\nmax_age_hours = 3\n", encoding="utf-8")
    assert _resolve(home=home).data_home_source == "default"


# --- Redirect only at the default location (CFG-053) --------------------------------------


def test_redirect_read_only_at_default_location__CFG_053(tmp_path: Path) -> None:
    home, default_home = _isolated(tmp_path)
    first, second = tmp_path / "first", tmp_path / "second"
    _write_redirect(default_home, first)
    _write_redirect(first, second)  # a data.home inside the redirected home
    settings = _resolve(home=home)
    # Redirects do not chain: the redirected home's own data.home is never followed.
    assert (settings.data_home, settings.data_home_source) == (first, "redirect")

    service = ConfigService(
        settings.config_path,
        default_registry(),
        NoticeLog(),
        wrong_layer_keys=settings.wrong_layer_keys,
    )
    assert service.snapshot().get("data.home") is None
    notices = service.pending_notices()
    assert [n.code for n in notices] == ["CFG_KEY_IGNORED"]
    assert "wrong_layer" in notices[0].message and "data.home" in notices[0].message
    assert str(second) not in notices[0].message


def test_wrong_layer_keys_cover_every_home_but_the_default__CFG_053(tmp_path: Path) -> None:
    home, default_home = _isolated(tmp_path)
    plain = _resolve(home=home)
    assert plain.data_home_source == "default" and plain.wrong_layer_keys == frozenset()
    pointed = _resolve({"data_home": str(tmp_path / "a")}, home=home)
    assert pointed.wrong_layer_keys == frozenset({"data.home"})
    assert pointed.config_path == tmp_path / "a" / "config.toml"


# --- The variable set is closed (CFG-050) -------------------------------------------------

_NAME_RE = re.compile(r"^(RETRELLYSRAG|CLAUDE_PLUGIN_OPTION)_[A-Z0-9_]+$")
# CFG-050 credential variables; none is read in M0. Later tasks add the names they read.
_CREDENTIAL_VARIABLES: frozenset[str] = frozenset()
# Calls that may receive the whole environment mapping (no read of a name happens there).
_WHOLE_ENV_CALLS = {"resolve_process_settings", "dict"}


def _is_environ(node: ast.AST) -> bool:
    return (
        isinstance(node, ast.Attribute)
        and node.attr == "environ"
        and isinstance(node.value, ast.Name)
        and node.value.id == "os"
    ) or (isinstance(node, ast.Name) and node.id == "environ")


def _is_getenv(node: ast.AST) -> bool:
    return (isinstance(node, ast.Attribute) and node.attr == "getenv") or (
        isinstance(node, ast.Name) and node.id == "getenv"
    )


def _literal(node: ast.AST | None) -> str | None:
    if isinstance(node, ast.Constant) and isinstance(node.value, str):
        return node.value
    return None


def scan_environment_reads(source: str) -> list[str]:
    """Problems found in ``source``: a non-literal read, a name outside the closed set, or a
    string literal that is a configuration variable name but not an allowed one."""
    return scan_environment_tree(ast.parse(source))


def scan_environment_tree(tree: ast.Module) -> list[str]:
    """`scan_environment_reads` of a parsed module."""
    problems: list[str] = []
    allowed = ALLOWED_VARIABLES | _CREDENTIAL_VARIABLES
    parents = {child: parent for parent in ast.walk(tree) for child in ast.iter_child_nodes(parent)}

    def check_name(node: ast.AST, name: str | None, where: str) -> None:
        if name is None:
            problems.append(f"line {getattr(node, 'lineno', 0)}: non-literal read ({where})")
        elif name not in allowed:
            problems.append(f"line {getattr(node, 'lineno', 0)}: {name} is not an allowed name")

    for node in ast.walk(tree):
        if isinstance(node, ast.Call) and _is_getenv(node.func):
            check_name(node, _literal(node.args[0]) if node.args else None, "getenv")
        elif _is_environ(node):
            parent = parents.get(node)
            if isinstance(parent, ast.Subscript) and parent.value is node:
                check_name(node, _literal(parent.slice), "environ[...]")
            elif (
                isinstance(parent, ast.Attribute)
                and parent.value is node
                and parent.attr in {"get", "pop", "setdefault", "__contains__"}
            ):
                call = parents.get(parent)
                if isinstance(call, ast.Call) and call.func is parent and call.args:
                    check_name(node, _literal(call.args[0]), f"environ.{parent.attr}")
                else:
                    problems.append(f"line {node.lineno}: non-literal read (environ.{parent.attr})")
            elif isinstance(parent, ast.Compare) and node in parent.comparators:
                check_name(node, _literal(parent.left), "in environ")
            elif isinstance(parent, ast.Call) and node in parent.args:
                func = parent.func
                fname = func.id if isinstance(func, ast.Name) else getattr(func, "attr", "")
                if fname not in _WHOLE_ENV_CALLS:
                    problems.append(f"line {node.lineno}: whole environment passed to {fname}")
            elif isinstance(parent, (ast.Import, ast.ImportFrom)):
                continue
            else:
                problems.append(f"line {node.lineno}: whole environment used")
        elif isinstance(node, ast.Constant) and isinstance(node.value, str):
            if _NAME_RE.match(node.value) and node.value not in allowed:
                problems.append(f"line {node.lineno}: {node.value} is not an allowed name")
    return problems


def test_variable_set_is_closed__CFG_050() -> None:
    problems: dict[str, list[str]] = {}
    for path, tree in repo_parse.src_trees(SRC).items():  # parsed once for every scan of `src`
        found = scan_environment_tree(tree)
        if found:
            problems[str(path.relative_to(SRC))] = found
    assert not problems, problems
    assert ALLOWED_VARIABLES == {
        "RETRELLYSRAG_HOME",
        "RETRELLYSRAG_TOOLSETS",
        "RETRELLYSRAG_OFFLINE",
        "RETRELLYSRAG_PROJECT_DIR",
        "RETRELLYSRAG_PROFILE",
        "RETRELLYSRAG_DEFAULT_PROVIDER",
        "RETRELLYSRAG_PLUGIN_DATA",
        "RETRELLYSRAG_FORMAT",
    }


def test_closed_set_scan_catches_violations__CFG_050() -> None:
    bad = {
        "import os\nx = os.environ['RETRELLYSRAG_BUDGET']": "not an allowed name",
        "import os\nx = os.getenv('RETRELLYSRAG_TIER')": "not an allowed name",
        "import os\nx = os.environ.get(name)": "non-literal",
        "import os\nx = os.getenv(name)": "non-literal",
        "import os\nx = os.environ[name]": "non-literal",
        "import os\nfor k in os.environ: pass": "whole environment",
        "import os\nx = os.environ.copy()": "whole environment",
        "from os import environ\nx = environ.get(f'A{1}')": "non-literal",
        "import os\nx = list(os.environ)": "whole environment",
        "import os\nx = 'RETRELLYSRAG_MAGIC' in os.environ": "not an allowed name",
        "NAME = 'CLAUDE_PLUGIN_OPTION_API_KEY'": "not an allowed name",
    }
    for source, fragment in bad.items():
        found = scan_environment_reads(source)
        assert found and fragment in found[0], (source, found)
    good = (
        "import os\nx = os.environ.get('RETRELLYSRAG_HOME')\ny = os.environ['RETRELLYSRAG_FORMAT']",
        "import os\nx = os.getenv('RETRELLYSRAG_OFFLINE')",
        "import os\nresolve_process_settings({}, os.environ, role='cli')",
        "import os\nenv = dict(os.environ)",
    )
    for source in good:
        assert scan_environment_reads(source) == [], source


# --- Precedence and empty variables (CFG-051) ---------------------------------------------


def test_precedence_and_empty_variables__CFG_051(tmp_path: Path) -> None:
    home, default_home = _isolated(tmp_path)
    arg_dir, env_dir, file_dir = tmp_path / "a", tmp_path / "e", tmp_path / "f"
    _write_redirect(default_home, file_dir)
    env = {"RETRELLYSRAG_HOME": str(env_dir)}

    assert _resolve({"data_home": str(arg_dir)}, env, home=home).data_home == arg_dir
    assert _resolve({}, env, home=home).data_home == env_dir
    assert _resolve({}, {}, home=home).data_home == file_dir
    # An empty variable counts as unset: the file key supplies the value.
    assert _resolve({}, {"RETRELLYSRAG_HOME": ""}, home=home).data_home == file_dir
    # The same for every other variable of section 4.
    settings = _resolve(
        {},
        {
            "RETRELLYSRAG_PROFILE": "",
            "RETRELLYSRAG_PROJECT_DIR": "",
            "RETRELLYSRAG_PLUGIN_DATA": "",
            "RETRELLYSRAG_DEFAULT_PROVIDER": "",
            "RETRELLYSRAG_TOOLSETS": "",
            "RETRELLYSRAG_OFFLINE": "",
        },
        home=home,
    )
    assert settings.profile is None and settings.project_dir is None
    assert settings.plugin_data is None and settings.toolsets == frozenset({"query"})
    assert settings.offline is False and settings.notices == ()
    # An empty argument is unset too.
    assert _resolve({"data_home": ""}, env, home=home).data_home == env_dir


def test_profile_project_dir_and_plugin_data_pass_through__CFG_051() -> None:
    env = {
        "RETRELLYSRAG_PROFILE": "work",
        "RETRELLYSRAG_PROJECT_DIR": "/proj",
        "RETRELLYSRAG_PLUGIN_DATA": "/plugin/data",
        "RETRELLYSRAG_DEFAULT_PROVIDER": "claude",
    }
    s = _resolve({}, env)
    assert (s.profile, s.project_dir, s.plugin_data) == (
        "work",
        Path("/proj"),
        Path("/plugin/data"),
    )
    assert s.default_provider == "claude"
    s = _resolve({"profile": "argp", "project_dir": "/argproj"}, env)
    assert (s.profile, s.project_dir) == ("argp", Path("/argproj"))


# --- Offline (CFG-052) --------------------------------------------------------------------


def test_offline_any_source_never_loosened__CFG_052() -> None:
    # An argument that is true wins over a variable that says 0.
    s = _resolve({"offline": True}, {"RETRELLYSRAG_OFFLINE": "0"})
    assert s.offline is True and s.notices == ()
    # A true variable with no argument is on; an argument of false does not loosen it.
    assert _resolve({}, {"RETRELLYSRAG_OFFLINE": "1"}).offline is True
    assert _resolve({"offline": False}, {"RETRELLYSRAG_OFFLINE": "yes"}).offline is True
    # Variable forms.
    for value in ("1", "true", "TRUE", "Yes", "yEs"):
        s = _resolve({}, {"RETRELLYSRAG_OFFLINE": value})
        assert s.offline is True and s.notices == (), value
    for value in ("0", "false", "No", "FALSE"):
        s = _resolve({}, {"RETRELLYSRAG_OFFLINE": value})
        assert s.offline is False and s.notices == (), value
    # Empty and unset have no effect.
    for env in ({}, {"RETRELLYSRAG_OFFLINE": ""}):
        s = _resolve({}, env)
        assert s.offline is False and s.notices == ()
    # Anything else fails closed: true, with a notice naming the variable and not the value.
    s = _resolve({}, {"RETRELLYSRAG_OFFLINE": "banana"})
    assert s.offline is True and _codes(s) == ["CFG_ENV_INVALID"]
    assert "RETRELLYSRAG_OFFLINE" in s.notices[0].message and "banana" not in s.notices[0].message
    # The notice appears even when the argument already makes offline true.
    assert _codes(_resolve({"offline": True}, {"RETRELLYSRAG_OFFLINE": "banana"})) == [
        "CFG_ENV_INVALID"
    ]


def test_offline_applies_to_both_roles__CFG_052__CFG_055() -> None:
    for role in ("server", "cli"):
        assert _resolve({}, {"RETRELLYSRAG_OFFLINE": "true"}, role=role).offline is True


# --- The CLI role (CFG-055) ---------------------------------------------------------------


def test_cli_settings__CFG_055(tmp_path: Path) -> None:
    env = {
        "CLAUDE_PLUGIN_OPTION_DATA_HOME": str(tmp_path / "from host"),
        "CLAUDE_PLUGIN_OPTION_PROFILE": "hostprofile",
        "RETRELLYSRAG_TOOLSETS": "bogus",  # ignored in full: not even validated
        "RETRELLYSRAG_FORMAT": "json",
    }
    home, default_home = _isolated(tmp_path)
    # The argument half: the CLI takes no `--toolsets` either, and does not validate it.
    s = _resolve({"toolsets": "bogus"}, env, role="cli", home=home)
    assert s.data_home == default_home and s.data_home_source == "default"
    assert s.profile is None
    assert s.output == "json"
    assert s.toolsets == frozenset({"query", "admin", "work"})  # the CLI has every toolset
    assert s.notices == ()
    # The CLI still honours the other RETRELLYSRAG_* variables.
    s = _resolve({}, {"RETRELLYSRAG_HOME": str(tmp_path / "x")}, role="cli", home=home)
    assert s.data_home == tmp_path / "x" and s.data_home_source == "environment"


def test_server_ignores_cli_only_settings__CFG_055() -> None:
    s = _resolve({"output": "json"}, {"RETRELLYSRAG_FORMAT": "xml"}, role="server")
    assert s.output is None and s.notices == ()  # never read, so never invalid
    s = _resolve({}, {"RETRELLYSRAG_FORMAT": "json"}, role="server")
    assert s.output is None


def test_output_default_argument_and_variable__CFG_055() -> None:
    assert _resolve({}, {}, role="cli").output == "human"
    assert _resolve({"output": "json"}, {"RETRELLYSRAG_FORMAT": "human"}, role="cli").output == (
        "json"
    )
    assert _resolve({}, {"RETRELLYSRAG_FORMAT": "human"}, role="cli").output == "human"
    assert _resolve({}, {"RETRELLYSRAG_FORMAT": ""}, role="cli").output == "human"


# --- Invalid process settings (CFG-057) ---------------------------------------------------


def test_invalid_process_settings__CFG_057() -> None:
    with pytest.raises(UsageError) as exc:
        _resolve({"toolsets": "query,bogus"})
    assert exc.value.code == "PLG_USAGE" and not exc.value.retryable
    assert isinstance(exc.value, RagError) and exc.value.hint
    assert "bogus" not in exc.value.message

    with pytest.raises(UsageError):
        _resolve({}, {"RETRELLYSRAG_TOOLSETS": "admin,nope"})
    for bad in (",", " , ", "query,,Admin"):
        with pytest.raises(UsageError):
            _resolve({"toolsets": bad})

    # An invalid format is ignored with a notice; the default applies.
    s = _resolve({}, {"RETRELLYSRAG_FORMAT": "xml"}, role="cli")
    assert s.output == "human" and _codes(s) == ["CFG_ENV_INVALID"]
    assert "RETRELLYSRAG_FORMAT" in s.notices[0].message and "xml" not in s.notices[0].message
    # The next source in the chain supplies the value: the argument beats the variable, so
    # the invalid variable is not even consulted when the argument is given.
    s = _resolve({"output": "json"}, {"RETRELLYSRAG_FORMAT": "xml"}, role="cli")
    assert s.output == "json"
    with pytest.raises(UsageError):
        _resolve({"output": "xml"}, {}, role="cli")


def test_default_provider_follows_the_registry__CFG_057() -> None:
    """Until `models.default_provider` is registered (M4, PLG-056) the process cannot judge the
    variable's values and passes it through; once it is registered, a value outside its values
    is ignored with `CFG_ENV_INVALID`. The test reads the registry, so it changes meaning with
    the key, not with the date."""
    s = _resolve({}, {"RETRELLYSRAG_DEFAULT_PROVIDER": "no-such-provider"})
    if "models.default_provider" in {spec.key for spec in default_registry().keys()}:
        assert _codes(s) == ["CFG_ENV_INVALID"]
        assert s.default_provider != "no-such-provider"
        assert "no-such-provider" not in s.notices[0].message  # a notice never names the value
    else:
        assert s.default_provider == "no-such-provider" and s.notices == ()


# --- Arguments and variables table (CFG-903) ----------------------------------------------


def _spec_rows() -> list[list[str]]:
    rows = table_rows(section_lines(CONFIG_SPEC, "## 4. "))
    return [r for r in rows if len(r) == 5]


def test_spec_table_matches_allowed_variables__CFG_903__CFG_050() -> None:
    spec_vars = {
        name
        for row in _spec_rows()
        for name in code_names(row[2])
        if name.startswith("RETRELLYSRAG_")
    }
    assert spec_vars == ALLOWED_VARIABLES


def test_arguments_and_variables__CFG_903(tmp_path: Path) -> None:
    home, default_home = _isolated(tmp_path)
    rows = {row[0]: row for row in _spec_rows()}
    assert set(rows) >= {"Data home", "Toolsets", "Offline switch", "CLI output format"}
    assert code_names(rows["Data home"][1]) == ["--data-home"]
    assert code_names(rows["Toolsets"][1]) == ["--toolsets"]
    assert code_names(rows["Offline switch"][1]) == ["--offline"]
    assert code_names(rows["CLI output format"][1]) == ["--output", "--json"]

    # Data home: argument over variable over file over default (CFG-051).
    _write_redirect(default_home, tmp_path / "file")
    arg_home, env_home = str(tmp_path / "a"), str(tmp_path / "e")
    assert _resolve(
        {"data_home": arg_home}, {"RETRELLYSRAG_HOME": env_home}, home=home
    ).data_home == Path(arg_home)
    assert _resolve({}, {"RETRELLYSRAG_HOME": env_home}, home=home).data_home == Path(env_home)
    assert _resolve({}, {}, home=home).data_home == tmp_path / "file"
    # Toolsets: argument, variable, `query`.
    assert _resolve({"toolsets": "admin"}, {"RETRELLYSRAG_TOOLSETS": "work"}).toolsets == {"admin"}
    assert _resolve({}, {"RETRELLYSRAG_TOOLSETS": "work"}).toolsets == {"work"}
    assert _resolve({}, {}).toolsets == {"query"}
    # Offline: true from the argument or the variable, never loosened.
    assert _resolve({"offline": True}, {}).offline
    assert _resolve({}, {"RETRELLYSRAG_OFFLINE": "1"}).offline
    assert not _resolve({}, {}).offline
    # Output: argument, variable, `human`.
    assert _resolve({"output": "json"}, {"RETRELLYSRAG_FORMAT": "human"}, role="cli").output == (
        "json"
    )
    assert _resolve({}, {"RETRELLYSRAG_FORMAT": "json"}, role="cli").output == "json"
    assert _resolve({}, {}, role="cli").output == "human"


# --- Toolsets (API-111) -------------------------------------------------------------------


def test_toolsets_from_argument_variable_default__API_111() -> None:
    assert _resolve({"toolsets": "query,admin"}, {}).toolsets == {"query", "admin"}
    assert _resolve({"toolsets": ["query", "admin"]}, {}).toolsets == {"query", "admin"}
    assert _resolve({"toolsets": "query,admin"}, {"RETRELLYSRAG_TOOLSETS": "work"}).toolsets == {
        "query",
        "admin",
    }
    assert _resolve({}, {"RETRELLYSRAG_TOOLSETS": "admin"}).toolsets == {"admin"}
    assert _resolve({}, {}).toolsets == {"query"}
    assert _resolve({"toolsets": "work"}, {}).toolsets == {"work"}
    assert _resolve({"toolsets": " query , work "}, {}).toolsets == {"query", "work"}
    assert _resolve({"toolsets": "query,query"}, {}).toolsets == {"query"}
    assert isinstance(_resolve({}, {}).toolsets, frozenset)


# --- An unparseable default-location file (CFG-113) ---------------------------------------


def test_unparseable_default_config_without_override__CFG_113(tmp_path: Path) -> None:
    home, default_home = _isolated(tmp_path)
    default_home.mkdir(parents=True)
    (default_home / "config.toml").write_bytes(b"[data\nhome = ")
    before = sorted(p.name for p in default_home.iterdir())

    s = _resolve(home=home)
    assert s.data_home is None and s.data_home_source == "default"
    assert s.default_config_path == default_home / "config.toml"
    assert s.config_path is None
    assert sorted(p.name for p in default_home.iterdir()) == before  # nothing created

    # An argument or a variable settles the data home; the file is then not consulted.
    assert _resolve({"data_home": str(tmp_path / "a")}, home=home).data_home == tmp_path / "a"
    s = _resolve({}, {"RETRELLYSRAG_HOME": str(tmp_path / "e")}, home=home)
    assert s.data_home == tmp_path / "e"

    # A service built for the unknown data home refuses every call with CFG_FILE_INVALID.
    service = ConfigService(None, default_registry(), NoticeLog(), data_home_known=False)
    with pytest.raises(RagError) as exc:
        service.snapshot()
    assert exc.value.code == "CFG_FILE_INVALID" and not exc.value.retryable


def test_unreadable_default_config_counts_as_unparseable__CFG_113(tmp_path: Path) -> None:
    # A binary file that is not UTF-8 cannot be parsed either.
    home, default_home = _isolated(tmp_path)
    default_home.mkdir(parents=True)
    (default_home / "config.toml").write_bytes(b"\xff\xfe\x00bad")
    assert _resolve(home=home).data_home is None


# --- Satisfying the storage protocol (STO-019) --------------------------------------------


def test_process_settings_satisfy_cache_settings__STO_019(tmp_path: Path) -> None:
    home, default_home = _isolated(tmp_path)
    s = _resolve(home=home)
    settings: CacheSettings = s  # structural check for the type checker
    assert cache_dir(settings) == default_home / "cache"
    plugin = tmp_path / "plugin data"
    s = _resolve({}, {"RETRELLYSRAG_PLUGIN_DATA": str(plugin)}, home=home)
    assert cache_dir(s) == plugin


# --- Platform defaults -------------------------------------------------------------------


def test_real_platform_defaults_are_used_when_not_passed__STO_010(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """`platform` and `home` default to the running system. The home directory is a temporary
    one (`Path.home` is patched), so the real data home is never read; the expected default is
    this system's own rule applied to that home, so a hard-coded platform or home fails."""
    home = tmp_path / "user home é"
    home.mkdir()
    monkeypatch.setattr(Path, "home", classmethod(lambda cls: home))
    s = resolve_process_settings({}, {}, role="cli")  # no platform, no home, an empty environment
    expected = default_data_home(sys.platform, {}, home)
    assert s.data_home == expected and s.data_home_source == "default"
    assert cache_dir(s) == expected / "cache"
