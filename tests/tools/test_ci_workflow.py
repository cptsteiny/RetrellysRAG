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
    "'cpus', os.cpu_count(), 'physical_cores', psutil.cpu_count(logical=False), "
    "'memory_bytes', psutil.virtual_memory().total)\"",
    "uv run ruff check",
    "uv run ruff format --check",
    "uv run python tools/supply_chain/licence_scan.py",
    'uv run pytest -m "not manual" --junitxml=junit.xml',
    'uv run pytest -m "not manual" --serial --junitxml=junit-serial.xml',
    "uv run pytest -m probe -s -q -n 0",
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
# FT-F1: the only keys the workflow may hold. `shell`, `env`, `working-directory`, `needs`,
# `container`, `timeout-minutes` and the trigger filters can each switch a gate off while the
# `run` lines stay as they are, so any key outside these sets fails the check.
TOP_KEYS = {"name", "on", "permissions", "defaults", "env", "jobs"}
TRIGGERS = {"push", "pull_request", "workflow_dispatch"}
JOB_KEYS = {"name", "runs-on", "strategy", "env", "steps"}
STEP_KEYS = {"name", "uses", "run", "with"}
# R-25: `with:` keys on `uses:` steps. An action may carry only the keys listed here; both are
# empty today. Adding a key is a deliberate edit of this table, with the reason in a comment.
WITH_KEYS: dict[str, frozenset[str]] = {
    "actions/checkout": frozenset(),
    "astral-sh/setup-uv": frozenset(),
}
TOP_ENV = {"UV_PYTHON_PREFERENCE": "only-managed", "PYTHONUTF8": "1"}
JOB_ENV = {"test": {"UV_PYTHON": "${{ matrix.python }}"}, "supply-chain": {"UV_PYTHON": "3.13"}}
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


def _unknown_keys(where: str, mapping: Any, allowed: set[str]) -> list[str]:
    """Fail closed: a key outside the fixed set is a problem, whatever it does (FT-F1)."""
    if not isinstance(mapping, dict):
        return [f"{where} is not a mapping"]
    return [f"{where} has the key {key!r}" for key in mapping if key not in allowed]


def _with_problems(job: str, label: str, step: dict[str, Any]) -> list[str]:
    """`with` on a `uses` step is a mapping of scalars whose keys WITH_KEYS lists for the action
    (R-25). An action not in WITH_KEYS may not carry `with`."""
    where = f"job {job}, step {label!r}"
    action = str(step["uses"]).split("@")[0]
    given = step["with"]
    if not isinstance(given, dict):
        return [f"{where} has `with` that is not a block mapping of scalars"]
    problems = []
    for key, value in given.items():
        if action not in WITH_KEYS:
            problems.append(f"{where} uses {action}, which is not in WITH_KEYS, and has {key!r}")
        elif key not in WITH_KEYS[action]:
            problems.append(f"{where} passes {key!r} to {action}, which WITH_KEYS does not allow")
        if not isinstance(value, str | bool):
            problems.append(f"{where} has {key!r} that is not a scalar")
    return problems


def workflow_problems(text: str) -> list[str]:
    """Every way `text` fails to be the CI workflow RDM-104 asks for; empty when it is sound."""
    problems: list[str] = []
    try:
        workflow = parse_yaml(text)
    except AssertionError as error:
        return [f"ci.yml cannot be read: {error}"]
    problems += _unknown_keys("the workflow", workflow, TOP_KEYS)
    triggers = workflow.get("on")
    if not isinstance(triggers, dict) or not {"push", "pull_request"} <= set(triggers):
        problems.append("the workflow must run on push and pull_request")
    else:
        problems += _unknown_keys("on", triggers, TRIGGERS)
        for trigger, value in triggers.items():
            if value is not None:  # a filter (branches, types, paths, inputs) narrows the run
                problems.append(f"on.{trigger} must be empty, it holds {value}")
    if workflow.get("permissions") != {"contents": "read"}:
        problems.append(f"permissions are {workflow.get('permissions')}, expected contents: read")
    if workflow.get("defaults") != {"run": {"shell": "bash"}}:
        problems.append(f"defaults are {workflow.get('defaults')}, expected run.shell: bash")
    if workflow.get("env") != TOP_ENV:
        problems.append(f"the workflow env is {workflow.get('env')}, expected {TOP_ENV}")
    jobs = workflow.get("jobs") or {}
    if set(jobs) != {"test", "supply-chain"}:
        problems.append(f"jobs are {sorted(jobs)}, expected test and supply-chain")

    for name, expected in (("test", TEST_JOB_RUNS), ("supply-chain", SUPPLY_CHAIN_JOB_RUNS)):
        job = jobs.get(name) or {}
        problems += _unknown_keys(f"job {name}", job, JOB_KEYS)
        for forbidden in ("if", "continue-on-error"):
            if forbidden in job:
                problems.append(f"job {name} has {forbidden}")
        if "continue-on-error" in (job.get("strategy") or {}):
            problems.append(f"job {name} has strategy.continue-on-error")
        if job.get("env") != JOB_ENV[name]:
            problems.append(f"job {name} env is {job.get('env')}, expected {JOB_ENV[name]}")
        if name == "supply-chain":
            if "strategy" in job:
                problems.append("job supply-chain has a strategy")
            if job.get("runs-on") != "ubuntu-latest":
                problems.append("job supply-chain must run on ubuntu-latest")
        else:
            problems += _unknown_keys(
                "job test strategy", job.get("strategy"), {"fail-fast", "matrix"}
            )
            if (job.get("strategy") or {}).get("fail-fast") is not False:
                problems.append("job test must set strategy.fail-fast: false")
        steps = job.get("steps") or []
        runs = []
        for step in steps:
            label = step.get("name", step.get("uses", step.get("run", "?")))
            problems += _unknown_keys(f"job {name}, step {label!r}", step, STEP_KEYS)
            for forbidden in ("if", "continue-on-error"):
                if forbidden in step:
                    problems.append(f"job {name}, step {label!r} has {forbidden}")
            if "with" in step and "uses" not in step:
                problems.append(f"job {name}, step {label!r} has `with` on a run step")
            if "run" in step:
                runs.append(step["run"])
                for bypass in BYPASSES:
                    if bypass in step["run"]:
                        problems.append(f"job {name}, step {label!r} contains {bypass!r}")
            if "with" in step and "uses" in step:
                problems += _with_problems(name, label, step)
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


def _key_mutations(text: str) -> dict[str, str]:
    """FT-F1: edits that leave every `run` line intact and still switch a gate off."""
    audit = (
        "      - name: Advisory audit\n"
        "        run: uv run python tools/supply_chain/advisory_audit.py\n"
    )
    tests = '      - name: Tests\n        run: uv run pytest -m "not manual" --junitxml=junit.xml\n'
    steps_test = "    steps:\n      - name: Check out\n"
    job_env = "    env:\n      UV_PYTHON: ${{ matrix.python }}\n"
    top_env = "env:\n  UV_PYTHON_PREFERENCE: only-managed\n"
    for needle in (audit, tests, steps_test, job_env, top_env):
        assert needle in text, needle
    return {
        "step shell echo": text.replace(audit, audit + "        shell: echo {0}\n"),
        "step shell bash": text.replace(audit, audit + "        shell: bash\n"),
        "step env PYTEST_ADDOPTS": text.replace(
            tests, tests + "        env:\n          PYTEST_ADDOPTS: --collect-only\n"
        ),
        "step working directory": text.replace(tests, tests + "        working-directory: docs\n"),
        "job env PYTEST_ADDOPTS": text.replace(
            job_env, job_env + "      PYTEST_ADDOPTS: -k nomatch --co\n"
        ),
        "job env unknown name": text.replace(job_env, job_env + "      UV_NO_SYNC: 1\n"),
        "job env UV_PYTHON removed": text.replace(job_env, "    env:\n      PYTHONUTF8: 1\n"),
        "top env PYTEST_ADDOPTS": text.replace(
            top_env, top_env + "  PYTEST_ADDOPTS: --collect-only\n"
        ),
        "push branches filter": text.replace("  push:\n", "  push:\n    branches: [never-used]\n"),
        "pull_request types filter": text.replace(
            "  pull_request:\n", "  pull_request:\n    types: [closed]\n"
        ),
        "push paths filter": text.replace("  push:\n", "  push:\n    paths: [nothing]\n"),
        "workflow_dispatch filter": text.replace(
            "  workflow_dispatch:\n", "  workflow_dispatch:\n    inputs:\n      x:\n"
        ),
        "extra trigger": text.replace(
            "  workflow_dispatch:\n", "  workflow_dispatch:\n  schedule:\n"
        ),
        "job timeout": text.replace(
            "  supply-chain:\n", "  supply-chain:\n    timeout-minutes: 1\n"
        ),
        "job needs": text.replace("  supply-chain:\n", "  supply-chain:\n    needs: test\n"),
        "job container": text.replace(
            "  supply-chain:\n", "  supply-chain:\n    container: busybox\n"
        ),
        "job self-hosted": text.replace(
            "    runs-on: ubuntu-latest\n", "    runs-on: [self-hosted]\n"
        ),
        "job permissions": text.replace(
            "  supply-chain:\n", "  supply-chain:\n    permissions: write-all\n"
        ),
        "defaults shell": text.replace("    shell: bash\n", "    shell: echo {0}\n"),
        "defaults working directory": text.replace(
            "    shell: bash\n", "    shell: bash\n    working-directory: docs\n"
        ),
        "top-level unknown key": text.replace(
            "permissions:\n", "concurrency: x\npermissions:\n", 1
        ),
        "permissions widened": text.replace("  contents: read\n", "  contents: write\n"),
        "strategy max-parallel": text.replace(
            "      fail-fast: false\n", "      fail-fast: false\n      max-parallel: 1\n"
        ),
        "strategy fail-fast removed": text.replace("      fail-fast: false\n", ""),
        "setup with unknown key": text.replace(
            "      - name: Set up uv\n", "      - name: Set up uv\n        id: x\n", 1
        ),
        "step with on a run": text.replace(tests, tests + "        with:\n          x: y\n"),
    }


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
            'run: uv run pytest -m "not manual" --junitxml=junit.xml',
            'run: uv run pytest -m "not manual" --junitxml=junit.xml -x || exit 0',
        ),
        "serial pass with a failing guard": text.replace(
            "--serial --junitxml=junit-serial.xml",
            "--serial --junitxml=junit-serial.xml || exit 0",
        ),
        "serial pass removed": text.replace(
            '      - name: Tests, serial pass\n        run: uv run pytest -m "not manual" --serial '
            "--junitxml=junit-serial.xml\n\n",
            "",
        ),
        "unpinned action": text.replace(
            "actions/checkout@3d3c42e5aac5ba805825da76410c181273ba90b1", "actions/checkout@v7", 1
        ),
        **_key_mutations(text),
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


def _with_mutations(text: str) -> dict[str, tuple[str, str, str]]:
    """label -> (mutated text, step name, key that the problem must name)."""
    checkout = "        uses: actions/checkout@3d3c42e5aac5ba805825da76410c181273ba90b1  # v7.0.1\n"
    uv = "        uses: astral-sh/setup-uv@68559e99cc807c1eb7e9238fd43a15bba460eec2  # v10.3.3\n"
    assert checkout in text and uv in text
    other = (
        "      - name: Other\n"
        "        uses: actions/cache@0000000000000000000000000000000000000000\n"
        "        with:\n          path: x\n"
    )
    return {
        "ref on checkout": (
            text.replace(checkout, checkout + "        with:\n          ref: other-branch\n", 1),
            "Check out",
            "ref",
        ),
        "version on uv": (
            text.replace(uv, uv + "        with:\n          version: latest\n", 1),
            "Set up uv",
            "version",
        ),
        "action outside the allow-list": (
            text.replace(uv, uv + "\n" + other, 1),
            "Other",
            "path",
        ),
        "nested mapping": (
            text.replace(uv, uv + "        with:\n          cache:\n            key: x\n", 1),
            "Set up uv",
            "cache",
        ),
    }


def test_with_keys_on_uses_steps_are_allowed_per_action__RDM_104():
    assert workflow_problems(_text()) == []
    for label, (mutated, step, key) in _with_mutations(_text()).items():
        problems = workflow_problems(mutated)
        named = [p for p in problems if repr(step) in p and repr(key) in p]
        assert named, (label, problems)
