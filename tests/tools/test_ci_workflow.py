"""The CI workflow runs the locked install, the tests and every repository gate (Task 4)."""

import re
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
WORKFLOW = ROOT / ".github" / "workflows" / "ci.yml"


def test_ci_runs_locked_install_and_supply_chain_gates__RDM_104():
    text = WORKFLOW.read_text(encoding="utf-8")

    # Locked, wheels-only install (SEC-300; pyproject sets no-build, the flag repeats it).
    assert "uv sync --locked" in text
    assert "--no-build" in text
    assert "uv run pytest" in text

    for gate in (
        "tools/supply_chain/licence_scan.py",
        "tools/supply_chain/register_check.py",
        "tools/supply_chain/lock_checks.py",
        "tools/supply_chain/advisory_audit.py",
        "tools/spec_check.py",
        "tools/trace_check.py --milestone M0",
    ):
        assert gate in text, gate

    for system in ("ubuntu-latest", "windows-latest", "macos-latest"):
        assert system in text, system
    assert re.search(r"""python:\s*\[\s*["']3\.12["']\s*,\s*["']3\.13["']\s*\]""", text)

    assert "continue-on-error" not in text

    # Third-party actions are pinned by a full commit hash.
    for use in re.findall(r"uses:\s*(\S+)", text):
        assert re.fullmatch(r"[\w.-]+/[\w.-]+@[0-9a-f]{40}", use), use
