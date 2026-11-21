"""The CI workflow runs the locked install, the tests and every repository gate (Task 4).

The workflow is read with a small parser for the subset of YAML that `ci.yml` uses (block
mappings, block lists, flow lists of scalars, comments). No YAML library is in the lock, and the
parser drops comments, so a commented-out step is a missing step. The checks compare each gate's
`run` line exactly and refuse a bypass: `||`, `--report-only`, `if:` or `continue-on-error`.
"""

from __future__ import annotations

import re
from pathlib import Path
from typing import Any

import pytest

ROOT = Path(__file__).resolve().parents[2]
WORKFLOW = ROOT / ".github" / "workflows" / "ci.yml"

SYNC = "uv sync --locked --no-build"

# The commands of each job, in order, exactly as the workflow must spell them (RDM-104).
TEST_JOB_RUNS = [
    "uv python install ${{ matrix.python }}",
    SYNC,
    'uv run python -c "import os, psutil; print('
    "'cpus', os.cpu_count(), 'memory_bytes', psutil.virtual_memory().total)\"",
    "uv run ruff check",
    "uv run ruff format --check",
    "uv run python tools/supply_chain/licence_scan.py",
    'uv run pytest -m "not manual"',
    "uv run pytest -m probe -s -q",
]
SUPPLY_CHAIN_JOB_RUNS = [
    "uv python install 3.13",
    SYNC,
    "uv run python tools/supply_chain/licence_scan.py",
    "uv run python tools/supply_chain/register_check.py",
    "uv run python tools/supply_chain/lock_checks.py",
    "uv run python tools/supply_chain/advisory_audit.py",
    "uv run python tools/spec_check.py",
    "uv run python tools/trace_check.py --milestone M0",
]
OPERATING_SYSTEMS = ["ubuntu-latest", "windows-latest", "macos-latest"]
PYTHONS = ["3.12", "3.13"]
BYPASSES = ("||", "--report-only", "exit 0", "set +e", "continue-on-error", "; true")


# --- a parser for the subset of YAML that ci.yml uses -----------------------------------------


def _strip_comment(line: str) -> str:
    quote = ""
    for i, ch in enumerate(line):
        if quote:
            if ch == quote:
                quote = ""
        elif ch in "\"'" and (i == 0 or line[i - 1] in " :[,("):
            quote = ch
        elif ch == "#" and (i == 0 or line[i - 1] == " "):
            return line[:i]
    return line


def _scalar(text: str) -> Any:
    text = text.strip()
    if text.startswith("[") and text.endswith("]"):
        inner = text[1:-1].strip()
        return [_scalar(part) for part in _split_flow(inner)] if inner else []
    if len(text) >= 2 and text[0] == text[-1] and text[0] in "\"'":
        return text[1:-1]
    if text in ("true", "false"):
        return text == "true"
    return text


def _split_flow(text: str) -> list[str]:
    parts, depth, quote, current = [], 0, "", ""
    for ch in text:
        if quote:
            quote = "" if ch == quote else quote
        elif ch in "\"'":
            quote = ch
        elif ch == "[":
            depth += 1
        elif ch == "]":
            depth -= 1
        elif ch == "," and depth == 0:
            parts.append(current)
            current = ""
            continue
        current += ch
    parts.append(current)
    return parts


def _key_value(text: str) -> tuple[str, str] | None:
    match = re.match(r"^([A-Za-z0-9_.-]+):(?:\s+(.*))?$", text)
    return (match.group(1), match.group(2) or "") if match else None


def parse_yaml(text: str) -> Any:
    lines = []
    for raw in text.splitlines():
        stripped = _strip_comment(raw).rstrip()
        if stripped.strip():
            lines.append((len(stripped) - len(stripped.lstrip(" ")), stripped.strip()))
    value, position = _block(lines, 0, lines[0][0])
    assert position == len(lines), f"cannot parse line {lines[position]}"
    return value


def _block(lines: list[tuple[int, str]], start: int, indent: int) -> tuple[Any, int]:
    if lines[start][1].startswith("- "):
        return _sequence(lines, start, indent)
    return _mapping(lines, start, indent)


def _mapping(lines: list[tuple[int, str]], start: int, indent: int) -> tuple[dict, int]:
    result: dict[str, Any] = {}
    i = start
    while i < len(lines) and lines[i][0] == indent and not lines[i][1].startswith("- "):
        pair = _key_value(lines[i][1])
        assert pair is not None, f"not a mapping line: {lines[i][1]!r}"
        key, rest = pair
        assert key not in result, f"key {key!r} twice"
        i += 1
        if rest:
            result[key] = _scalar(rest)
        elif i < len(lines) and lines[i][0] > indent:
            result[key], i = _block(lines, i, lines[i][0])
        else:
            result[key] = None
    return result, i


def _sequence(lines: list[tuple[int, str]], start: int, indent: int) -> tuple[list, int]:
    result: list[Any] = []
    i = start
    while i < len(lines) and lines[i][0] == indent and lines[i][1].startswith("- "):
        item = lines[i][1][2:].strip()
        if _key_value(item):  # "- key: value": the mapping continues at indent + 2
            lines[i] = (indent + 2, item)
            value, i = _mapping(lines, i, indent + 2)
            result.append(value)
        else:
            result.append(_scalar(item))
            i += 1
    return result, i


# --- the checks ---------------------------------------------------------------------------------


def workflow_problems(text: str) -> list[str]:
    """Every way `text` fails to be the CI workflow RDM-104 asks for; empty when it is sound."""
    problems: list[str] = []
    try:
        workflow = parse_yaml(text)
    except AssertionError as error:
        return [f"ci.yml cannot be read: {error}"]
    triggers = workflow.get("on")
    if not isinstance(triggers, dict) or not {"push", "pull_request"} <= set(triggers):
        problems.append("the workflow must run on push and pull_request")
    jobs = workflow.get("jobs") or {}
    if set(jobs) != {"test", "supply-chain"}:
        problems.append(f"jobs are {sorted(jobs)}, expected test and supply-chain")

    for name, expected in (("test", TEST_JOB_RUNS), ("supply-chain", SUPPLY_CHAIN_JOB_RUNS)):
        job = jobs.get(name) or {}
        for forbidden in ("if", "continue-on-error"):
            if forbidden in job:
                problems.append(f"job {name} has {forbidden}")
        if "continue-on-error" in (job.get("strategy") or {}):
            problems.append(f"job {name} has strategy.continue-on-error")
        steps = job.get("steps") or []
        runs = []
        for step in steps:
            label = step.get("name", step.get("uses", step.get("run", "?")))
            for forbidden in ("if", "continue-on-error"):
                if forbidden in step:
                    problems.append(f"job {name}, step {label!r} has {forbidden}")
            if "run" in step:
                runs.append(step["run"])
                for bypass in BYPASSES:
                    if bypass in step["run"]:
                        problems.append(f"job {name}, step {label!r} contains {bypass!r}")
            if "uses" in step and not re.fullmatch(r"[\w.-]+/[\w.-]+@[0-9a-f]{40}", step["uses"]):
                problems.append(f"job {name}: {step['uses']} is not pinned by a commit hash")
        if runs != expected:
            problems.append(f"job {name} runs {runs}, expected {expected}")

    matrix = ((jobs.get("test") or {}).get("strategy") or {}).get("matrix") or {}
    if matrix.get("os") != OPERATING_SYSTEMS:
        problems.append(f"matrix os is {matrix.get('os')}, expected {OPERATING_SYSTEMS}")
    if matrix.get("python") != PYTHONS:
        problems.append(f"matrix python is {matrix.get('python')}, expected {PYTHONS}")
    if set(matrix) != {"os", "python"}:
        problems.append(f"matrix holds {sorted(matrix)}: include and exclude are not allowed")
    if (jobs.get("test") or {}).get("runs-on") != "${{ matrix.os }}":
        problems.append("the test job must run on ${{ matrix.os }}")
    return problems


def _text() -> str:
    return WORKFLOW.read_text(encoding="utf-8")


def test_ci_runs_locked_install_and_supply_chain_gates__RDM_104():
    assert workflow_problems(_text()) == []


def test_ci_trace_check_has_no_report_only__RDM_105():
    # Completion check 6: the trace check runs for the milestone being completed and fails
    # the job; `--report-only` is only for work in progress.
    workflow = parse_yaml(_text())
    runs = [s.get("run", "") for s in workflow["jobs"]["supply-chain"]["steps"]]
    assert "uv run python tools/trace_check.py --milestone M0" in runs
    assert not any("--report-only" in r for r in runs)


def test_ci_install_is_locked_and_wheels_only__SEC_300():
    workflow = parse_yaml(_text())
    for job in workflow["jobs"].values():
        syncs = [s["run"] for s in job["steps"] if s.get("run", "").startswith("uv sync")]
        assert syncs == [SYNC]


def test_ci_parser_reads_the_workflow_structure__RDM_104():
    workflow = parse_yaml(_text())
    matrix = workflow["jobs"]["test"]["strategy"]["matrix"]
    assert matrix == {"os": OPERATING_SYSTEMS, "python": PYTHONS}
    names = [s["name"] for s in workflow["jobs"]["supply-chain"]["steps"]]
    assert "Advisory audit" in names and "Trace check" in names
    assert workflow["env"]["PYTHONUTF8"] == "1"  # a quoted scalar loses its quotes


def _mutations() -> dict[str, str]:
    text = _text()
    advisory = "        run: uv run python tools/supply_chain/advisory_audit.py\n"
    trace = "        run: uv run python tools/trace_check.py --milestone M0\n"
    lock = "      - name: Lock checks\n"
    assert advisory in text and trace in text and lock in text
    return {
        "advisory audit commented out": text.replace(
            advisory, "        # run: uv run python tools/supply_chain/advisory_audit.py\n"
        ),
        "advisory audit commented out, echo instead": text.replace(
            advisory,
            "        # run: uv run python tools/supply_chain/advisory_audit.py\n"
            "        run: echo skipped\n",
        ),
        "or true": text.replace(advisory, advisory.rstrip("\n") + " || true\n"),
        "if false on a gate": text.replace(lock, lock + "        if: false\n"),
        "if on a job": text.replace(
            "  supply-chain:\n", "  supply-chain:\n    if: github.event_name == 'push'\n"
        ),
        "report only": text.replace(trace, trace.rstrip("\n") + " --report-only\n"),
        "continue on error": text.replace(lock, lock + "        continue-on-error: true\n"),
        "one operating system": text.replace(
            "os: [ubuntu-latest, windows-latest, macos-latest]",
            "os: [ubuntu-latest]  # windows-latest, macos-latest",
        ),
        "one python": text.replace('python: ["3.12", "3.13"]', 'python: ["3.13"]  # "3.12"'),
        "matrix exclude": text.replace(
            'python: ["3.12", "3.13"]\n',
            'python: ["3.12", "3.13"]\n        exclude:\n          - os: windows-latest\n',
        ),
        "unlocked sync": text.replace("uv sync --locked --no-build", "uv sync --no-build", 1),
        "tests with a failing guard": text.replace(
            'run: uv run pytest -m "not manual"', 'run: uv run pytest -m "not manual" -x || exit 0'
        ),
        "unpinned action": text.replace(
            "actions/checkout@3d3c42e5aac5ba805825da76410c181273ba90b1", "actions/checkout@v7", 1
        ),
        "gate removed": text.replace(
            "      - name: Review register\n        run: uv run python "
            "tools/supply_chain/register_check.py\n\n",
            "",
        ),
    }


@pytest.mark.parametrize("name", sorted(_mutations()))
def test_ci_workflow_check_refuses_a_bypassed_gate__RDM_104__RDM_105(name):
    # R4-F3, R3-F20: each of these used to pass the substring checks.
    mutated = _mutations()[name]
    assert mutated != _text(), name
    assert workflow_problems(mutated), name
