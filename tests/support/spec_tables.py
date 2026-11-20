"""Read the markdown tables of the specification files (M0 plan Tasks 8 and later).

Tests that compare code with a spec parse the spec file itself, so the two cannot drift.
"""

from __future__ import annotations

import re
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[2]
SPECS = REPO_ROOT / "docs" / "specs"

MASTER_SPEC = SPECS / "00-master-spec.md"
STORAGE_SPEC = SPECS / "02-storage.md"
CONFIG_SPEC = SPECS / "12-configuration.md"


def section_lines(path: Path, heading_prefix: str) -> list[str]:
    """Lines of the section whose heading starts with ``heading_prefix`` (for example
    ``"### 5.1 "``), up to the next heading of the same or a higher level."""
    lines = path.read_text(encoding="utf-8").splitlines()
    level = len(heading_prefix) - len(heading_prefix.lstrip("#"))
    start = next(i for i, line in enumerate(lines) if line.startswith(heading_prefix))
    out: list[str] = []
    for line in lines[start + 1 :]:
        m = re.match(r"^(#+) ", line)
        if m and len(m.group(1)) <= level:
            break
        out.append(line)
    return out


def table_rows(lines: list[str]) -> list[list[str]]:
    """Cells of every table row (header and separator rows removed)."""
    rows: list[list[str]] = []
    for line in lines:
        if not line.startswith("|"):
            continue
        cells = [c.strip() for c in line.strip().strip("|").split("|")]
        if all(re.fullmatch(r":?-+:?", c) for c in cells):
            continue
        rows.append(cells)
    return rows[1:] if rows else rows  # drop the header row of the first table


def code_names(cell: str) -> list[str]:
    """The backticked names of a cell, in order."""
    return re.findall(r"`([^`]+)`", cell)


def master_switches() -> list[str]:
    """Switch names of master section 6.2."""
    rows = table_rows(section_lines(MASTER_SPEC, "### 6.2 "))
    return [code_names(r[0])[0] for r in rows if r and code_names(r[0])]


def master_roles() -> list[str]:
    """Model role names of master section 7."""
    rows = table_rows(section_lines(MASTER_SPEC, "## 7. "))
    return [code_names(r[0])[0] for r in rows if len(r) >= 3 and code_names(r[0])]


def master_conflict_types() -> list[str]:
    """Conflict types of master section 8.4."""
    for r in table_rows(section_lines(MASTER_SPEC, "### 8.4 ")):
        if r[0] == "Conflict type":
            return code_names(r[1])
    raise AssertionError("conflict type row not found")
