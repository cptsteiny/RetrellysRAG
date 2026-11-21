"""Process settings: the arguments and variables of spec 12 section 4, and the data home.

The server and the command-line tool call ``resolve_process_settings`` once at start. Each
setting follows the order of CFG-051: argument, then variable, then the file key, then the
default. An empty variable or argument is unset (CFG-051). The set of variables is closed
(CFG-050): ``ALLOWED_VARIABLES`` lists the ``RETRELLYSRAG_*`` names this module reads, and no
other module of the package reads the process environment for configuration.

The data home follows STO-011: the ``--data-home`` argument, the variable
``RETRELLYSRAG_HOME``, the ``data.home`` redirect in the ``config.toml`` at the default
location, then the platform default (STO-010). Only the file at the default location is read
for the redirect, and only when neither the argument nor the variable is set, so redirects
never chain (CFG-053). If that file cannot be parsed and nothing overrides it, the data home
is unknown (``data_home`` is ``None``, CFG-113) and nothing is created.

The role decides which variables are read (CFG-055). The server reads ``--toolsets`` and
``RETRELLYSRAG_TOOLSETS`` and never ``RETRELLYSRAG_FORMAT``. The command-line tool reads
``RETRELLYSRAG_FORMAT`` and never ``RETRELLYSRAG_TOOLSETS``. Neither reads a
``CLAUDE_PLUGIN_OPTION_*`` variable: the launcher turns those into arguments or variables
(PLG-033).

Two reads are not configuration and are not in the closed set: ``LOCALAPPDATA`` and
``XDG_DATA_HOME`` give the platform default data home (STO-010).

Notices name a variable and never its value (CFG-057).
"""

from __future__ import annotations

import sys
from collections.abc import Collection, Mapping
from dataclasses import dataclass
from pathlib import Path, PurePosixPath
from typing import Literal

from retrellysrag.config.registry import default_registry
from retrellysrag.config.userfile import load_user_file
from retrellysrag.model.errors import RagError, make_error
from retrellysrag.model.notices import Notice, make_notice

__all__ = [
    "ALLOWED_VARIABLES",
    "ProcessSettings",
    "UsageError",
    "default_data_home",
    "resolve_process_settings",
]

ENV_HOME = "RETRELLYSRAG_HOME"
ENV_TOOLSETS = "RETRELLYSRAG_TOOLSETS"
ENV_OFFLINE = "RETRELLYSRAG_OFFLINE"
ENV_PROJECT_DIR = "RETRELLYSRAG_PROJECT_DIR"
ENV_PROFILE = "RETRELLYSRAG_PROFILE"
ENV_DEFAULT_PROVIDER = "RETRELLYSRAG_DEFAULT_PROVIDER"
ENV_PLUGIN_DATA = "RETRELLYSRAG_PLUGIN_DATA"
ENV_FORMAT = "RETRELLYSRAG_FORMAT"

ALLOWED_VARIABLES: frozenset[str] = frozenset(
    {
        ENV_HOME,
        ENV_TOOLSETS,
        ENV_OFFLINE,
        ENV_PROJECT_DIR,
        ENV_PROFILE,
        ENV_DEFAULT_PROVIDER,
        ENV_PLUGIN_DATA,
        ENV_FORMAT,
    }
)

TOOLSETS: frozenset[str] = frozenset({"query", "admin", "work"})  # API-111, D-072
OUTPUT_FORMATS: tuple[str, ...] = ("human", "json")  # PLG-310
_TRUE_WORDS = frozenset({"1", "true", "yes"})
_FALSE_WORDS = frozenset({"0", "false", "no"})
_DATA_DIR_NAME = "retrellysrag"

Role = Literal["server", "cli"]


class UsageError(RagError):
    """An invalid command line or process setting: exit code 2 with ``PLG_USAGE`` (CFG-057)."""

    def __init__(self, *, detail: dict[str, object] | None = None) -> None:
        err = make_error("PLG_USAGE", detail=detail)
        super().__init__(err.code, err.message, err.retryable, err.hint, err.detail)


@dataclass(frozen=True)
class ProcessSettings:
    """The settings fixed for the life of the process.

    ``data_home`` is ``None`` when the data home cannot be determined (CFG-113).
    ``toolsets`` is every toolset for the CLI. ``output`` is ``None`` for the server.
    ``default_provider``, ``profile`` and ``project_dir`` are passed through; M1 uses them.
    """

    data_home: Path | None
    data_home_source: Literal["argument", "environment", "redirect", "default"]
    default_config_path: Path
    toolsets: frozenset[str]
    offline: bool
    output: Literal["human", "json"] | None
    plugin_data: Path | None
    profile: str | None
    project_dir: Path | None
    notices: tuple[Notice, ...]
    default_provider: str | None = None

    @property
    def config_path(self) -> Path | None:
        """The ``config.toml`` of the data home, or ``None`` when the data home is unknown."""
        return None if self.data_home is None else self.data_home / "config.toml"

    @property
    def wrong_layer_keys(self) -> frozenset[str]:
        """Keys the data home's ``config.toml`` may not hold (CFG-053): ``data.home`` is read
        only from the file at the default location, so any other home ignores it."""
        if self.data_home_source == "default":
            return frozenset()
        return frozenset({"data.home"})


def default_data_home(platform: str, env: Mapping[str, str], home: Path) -> Path:
    """The platform default data home (STO-010). Local, not roaming."""
    if platform == "win32":
        local = env.get("LOCALAPPDATA")
        base = Path(local) if local else home / "AppData" / "Local"
        return base / _DATA_DIR_NAME
    if platform == "darwin":
        return home / "Library" / "Application Support" / _DATA_DIR_NAME
    xdg = env.get("XDG_DATA_HOME")
    # The XDG rule: a relative path in the variable is invalid and ignored. Absoluteness is
    # judged by POSIX rules, the platform the variable belongs to, whatever the host is.
    if xdg and PurePosixPath(xdg).is_absolute():
        return Path(xdg) / _DATA_DIR_NAME
    return home / ".local" / "share" / _DATA_DIR_NAME


def _arg_text(args: Mapping[str, object], name: str) -> str | None:
    value = args.get(name)
    if value is None or value == "":
        return None
    if not isinstance(value, str):
        raise UsageError(detail={"argument": name})
    return value


def _var(env: Mapping[str, str], name: str) -> str | None:
    value = env.get(name)
    return value if value else None  # empty counts as unset (CFG-051)


def _parse_toolsets(raw: object, source: str) -> frozenset[str]:
    if isinstance(raw, str):
        names = [part.strip() for part in raw.split(",")]
    elif isinstance(raw, Collection):
        names = [str(part).strip() for part in raw]
    else:
        raise UsageError(detail={"argument": source})
    names = [n for n in names if n]
    if not names or any(n not in TOOLSETS for n in names):
        raise UsageError(detail={"argument": source, "allowed": sorted(TOOLSETS)})
    return frozenset(names)


def _server_toolsets(args: Mapping[str, object], env: Mapping[str, str]) -> frozenset[str]:
    arg = args.get("toolsets")
    if arg is not None and arg != "":
        return _parse_toolsets(arg, "--toolsets")
    var = _var(env, ENV_TOOLSETS)
    if var is not None:
        return _parse_toolsets(var, ENV_TOOLSETS)
    return frozenset({"query"})


def _offline(args: Mapping[str, object], env: Mapping[str, str], notices: list[Notice]) -> bool:
    """On when any source is true (CFG-052); a variable never loosens the argument."""
    on = args.get("offline") is True
    var = _var(env, ENV_OFFLINE)
    if var is None:
        return on
    word = var.strip().lower()
    if word in _TRUE_WORDS:
        return True
    if word in _FALSE_WORDS:
        return on
    notices.append(make_notice("CFG_ENV_INVALID", variable=ENV_OFFLINE, key_extra=ENV_OFFLINE))
    return True  # fails closed


def _output(
    args: Mapping[str, object], env: Mapping[str, str], notices: list[Notice]
) -> Literal["human", "json"]:
    arg = _arg_text(args, "output")
    if arg is not None:
        if arg not in OUTPUT_FORMATS:
            raise UsageError(detail={"argument": "--output", "allowed": list(OUTPUT_FORMATS)})
        return arg  # type: ignore[return-value]
    var = _var(env, ENV_FORMAT)
    if var is not None:
        if var in OUTPUT_FORMATS:
            return var  # type: ignore[return-value]
        notices.append(make_notice("CFG_ENV_INVALID", variable=ENV_FORMAT, key_extra=ENV_FORMAT))
    return "human"


def _redirect(default_config: Path) -> tuple[bool, Path | None]:
    """Read the ``data.home`` redirect of the file at the default location (STO-011).

    Returns ``(parsed, target)``. A missing file is parsed and has no redirect; a file that
    cannot be read or parsed is not parsed (CFG-113). Reading creates nothing.
    """
    layer = load_user_file(default_config, default_registry())
    if not layer.parse_ok:
        return False, None
    target = layer.values.get("data.home")
    if isinstance(target, str) and target:
        return True, Path(target)
    return True, None


def resolve_process_settings(
    args: Mapping[str, object],
    env: Mapping[str, str],
    *,
    role: Role,
    platform: str | None = None,
    home: Path | None = None,
) -> ProcessSettings:
    """Resolve the settings of section 4 for one process.

    ``args`` maps argument names without dashes and with underscores (``data_home``,
    ``toolsets``, ``offline``, ``project_dir``, ``profile``, ``output``) to values. ``env`` is
    the environment mapping. ``platform`` (``sys.platform`` by default) and ``home`` (the
    user's home by default) are parameters so a test never reads the real ones. Raises
    ``UsageError`` for an invalid toolset or output argument (CFG-057).
    """
    plat = platform if platform is not None else sys.platform
    user_home = home if home is not None else Path.home()
    notices: list[Notice] = []

    default_home = default_data_home(plat, env, user_home)
    default_config = default_home / "config.toml"

    data_home: Path | None
    source: Literal["argument", "environment", "redirect", "default"]
    arg_home = _arg_text(args, "data_home")
    env_home = _var(env, ENV_HOME)
    if arg_home is not None:
        data_home, source = Path(arg_home), "argument"
    elif env_home is not None:
        data_home, source = Path(env_home), "environment"
    else:
        parsed, target = _redirect(default_config)
        if not parsed:
            data_home, source = None, "default"  # CFG-113
        elif target is not None:
            data_home, source = target, "redirect"
        else:
            data_home, source = default_home, "default"

    toolsets = _server_toolsets(args, env) if role == "server" else TOOLSETS
    offline = _offline(args, env, notices)
    output = _output(args, env, notices) if role == "cli" else None

    plugin_data = _var(env, ENV_PLUGIN_DATA)
    project_dir = _arg_text(args, "project_dir") or _var(env, ENV_PROJECT_DIR)
    return ProcessSettings(
        data_home=data_home,
        data_home_source=source,
        default_config_path=default_config,
        toolsets=toolsets,
        offline=offline,
        output=output,
        plugin_data=Path(plugin_data) if plugin_data is not None else None,
        profile=_arg_text(args, "profile") or _var(env, ENV_PROFILE),
        project_dir=Path(project_dir) if project_dir is not None else None,
        notices=tuple(notices),
        default_provider=_var(env, ENV_DEFAULT_PROVIDER),
    )
