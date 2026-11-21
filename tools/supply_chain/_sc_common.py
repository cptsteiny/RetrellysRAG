"""Small helpers shared by the supply-chain scripts (standard library only)."""

from __future__ import annotations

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
# M1 replaces it with the PyPI release, which carries hashes. No other package may be local.
FIRST_PARTY_PACKAGES = ("retrellysrag",)
LOCAL_WHEEL_REGISTRY = "wheels"


def normalize_name(name: str) -> str:
    """PEP 503 normalisation: lower case, runs of `-`, `_` and `.` become one `-`."""
    return re.sub(r"[-_.]+", "-", name).lower()


def load_toml(path: Path) -> dict[str, Any]:
    with path.open("rb") as handle:
        return tomllib.load(handle)


def is_first_party_wheel(package: dict[str, Any]) -> bool:
    """True for the named first-party package recorded with `registry = "wheels"` (M0)."""
    return (
        package.get("source", {}).get("registry") == LOCAL_WHEEL_REGISTRY
        and normalize_name(package.get("name", "")) in FIRST_PARTY_PACKAGES
    )


def registry_packages(lock: dict[str, Any]) -> list[dict[str, Any]]:
    """The packages a lock takes from a registry, without the first-party local wheel."""
    return [
        p
        for p in lock.get("package", [])
        if "registry" in p.get("source", {}) and not is_first_party_wheel(p)
    ]
