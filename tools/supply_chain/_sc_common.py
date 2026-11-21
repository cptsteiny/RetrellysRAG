"""Small helpers shared by the supply-chain scripts (standard library only)."""

from __future__ import annotations

import datetime
import re
import tomllib
from pathlib import Path
from typing import Any

REPO_ROOT = Path(__file__).resolve().parents[2]
DEFAULT_PYPROJECT = REPO_ROOT / "pyproject.toml"
DEFAULT_LOCK = REPO_ROOT / "uv.lock"
DEFAULT_POLICY = REPO_ROOT / "supply-chain" / "policy.toml"
DEFAULT_REGISTER = REPO_ROOT / "supply-chain" / "register.toml"
DEFAULT_README = REPO_ROOT / "supply-chain" / "README.md"
DEFAULT_RUNTIME_LOCK = REPO_ROOT / "plugin" / "runtime" / "uv.lock"
DEFAULT_RUNTIME_PYPROJECT = REPO_ROOT / "plugin" / "runtime" / "pyproject.toml"

PYPI_REGISTRY = "https://pypi.org/simple"
PYPI_FILE_HOSTS = ("files.pythonhosted.org",)

# The one package the runtime lock takes from a local `find-links` directory in M0 (D-047). uv
# records such a wheel by path only, with no hash, so `--locked` cannot pin its content (R4-F5).
# PLG-168 (M1) replaces it with the PyPI release, which carries hashes, and removes this
# exception. No other package may be local.
FIRST_PARTY_PACKAGES = ("retrellysrag",)
LOCAL_WHEEL_REGISTRY = "wheels"


def normalize_name(name: str) -> str:
    """PEP 503 normalisation: lower case, runs of `-`, `_` and `.` become one `-`."""
    return re.sub(r"[-_.]+", "-", name).lower()


class PolicyError(ValueError):
    """An entry of `supply-chain/policy.toml` that is incomplete or malformed."""


def policy_date(value: Any, where: str, key: str) -> datetime.date:
    """A TOML date, or an ISO `YYYY-MM-DD` string, from a policy entry; else `PolicyError`."""
    if isinstance(value, datetime.datetime):
        raise PolicyError(f"{where}: {key} must be a date, not a date and time")
    if isinstance(value, datetime.date):
        return value
    if isinstance(value, str):
        try:
            return datetime.date.fromisoformat(value)
        except ValueError:
            pass
    raise PolicyError(f"{where}: {key} must be a date such as 2026-11-21, got {value!r}")


def policy_text(entry: Any, where: str, key: str) -> str:
    """A non-empty string field of a policy entry; else `PolicyError`."""
    value = entry.get(key) if isinstance(entry, dict) else None
    if not isinstance(value, str) or not value.strip():
        raise PolicyError(f"{where}: {key} must be a non-empty string")
    return value


def load_toml(path: Path) -> dict[str, Any]:
    with path.open("rb") as handle:
        return tomllib.load(handle)


_LOCAL_WHEEL_FILE = re.compile(r"[A-Za-z0-9_.+!-]+\.whl")


def is_first_party_wheel(package: dict[str, Any]) -> bool:
    """True for the named first-party package recorded as a local `find-links` wheel (M0).

    The exemption is structural (FT-F2): the source is the relative `wheels` find-links
    directory, there is no sdist, and every wheel is a bare file name under it, recorded by
    `path` alone (no `url`, no `hash`, no `/`, `\\` or `..`). Anything else is checked as an
    ordinary package, and so fails.
    """
    if normalize_name(package.get("name", "")) not in FIRST_PARTY_PACKAGES:
        return False
    if package.get("source") != {"registry": LOCAL_WHEEL_REGISTRY} or "sdist" in package:
        return False
    wheels = package.get("wheels")
    return (
        isinstance(wheels, list)
        and bool(wheels)
        and all(
            isinstance(w, dict)
            and set(w) == {"path"}
            and isinstance(w["path"], str)
            and _LOCAL_WHEEL_FILE.fullmatch(w["path"]) is not None
            and ".." not in w["path"]
            for w in wheels
        )
    )


def registry_packages(lock: dict[str, Any]) -> list[dict[str, Any]]:
    """The packages a lock takes from a registry, without the first-party local wheel."""
    return [
        p
        for p in lock.get("package", [])
        if "registry" in p.get("source", {}) and not is_first_party_wheel(p)
    ]
