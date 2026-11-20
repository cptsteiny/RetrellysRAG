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


def normalize_name(name: str) -> str:
    """PEP 503 normalisation: lower case, runs of `-`, `_` and `.` become one `-`."""
    return re.sub(r"[-_.]+", "-", name).lower()


def load_toml(path: Path) -> dict[str, Any]:
    with path.open("rb") as handle:
        return tomllib.load(handle)
