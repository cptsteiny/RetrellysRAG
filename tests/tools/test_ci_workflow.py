"""The CI workflows run the locked install, the tests and every repository gate (Tasks 4 and 14).

`ci.yml` and `docs.yml` are read with a small parser for the subset of YAML they use (block
mappings, block lists, flow lists of scalars, comments). No YAML library is in the lock, and the
parser drops comments, so a commented-out step is a missing step. The checks compare each gate's
`run` line exactly and refuse a bypass: `||`, `--report-only`, `if:` or `continue-on-error`.
The one `if:` allowed is the budget step's, which runs on Linux with Python 3.13 only (RDM-224).
RDM-225 clauses (1) to (7) are checked against both files, each by a planted copy that misses it.
"""

from __future__ import annotations

import functools
import re
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import pytest

ROOT = Path(__file__).resolve().parents[2]
WORKFLOWS = ROOT / ".github" / "workflows"
WORKFLOW = WORKFLOWS / "ci.yml"
DOCS_WORKFLOW = WORKFLOWS / "docs.yml"
ROADMAP = ROOT / "docs" / "specs" / "16-roadmap.md"

SYNC = "uv sync --locked --no-build"

# RDM-225: "documents" are the files under `docs/` and `.claude/` and the Markdown files at the
# top of the repository (`*` does not cross a directory). `ci.yml` ignores a push that changes
# only these; `docs.yml` runs on a push that changes any of them. One list serves both.
DOCUMENTS = ["docs/**", ".claude/**", "*.md"]
TIMEOUT_MINUTES = 30  # [CAL] RDM-225 (4)
CONCURRENCY = {
    "group": "${{ github.workflow }}-${{ github.ref }}-${{ github.event_name }}",
    "cancel-in-progress": True,
}
# RDM-225 (6): the cache of uv's downloads, keyed on the lock file.
SETUP_UV_WITH = {"enable-cache": True, "cache-dependency-glob": "uv.lock"}
# RDM-224 (4): the budget step reads both JUnit files; only the Linux, Python 3.13 leg runs it.
BUDGET_RUN = "uv run python tools/test_budget.py junit.xml junit-serial.xml --total-limit 300"
BUDGET_IF = "matrix.os == 'ubuntu-latest' && matrix.python == '3.13'"
SPEC_CHECK = "uv run python tools/spec_check.py"
TRACE_CHECK = "uv run python tools/trace_check.py --milestone M0"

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
    BUDGET_RUN,
    "uv run pytest -m probe -s -q -n 0",
]
SUPPLY_CHAIN_JOB_RUNS = [
    "uv python install 3.13",
    SYNC,
    "uv run python tools/supply_chain/licence_scan.py",
    "uv run python tools/supply_chain/register_check.py",
    "uv run python tools/supply_chain/lock_checks.py",
    "uv run python tools/supply_chain/advisory_audit.py",
    SPEC_CHECK,
    TRACE_CHECK,
]
# RDM-225 (2): tests under `config` and `pipeline` read spec tables too (U5-F1).
DOCS_SUITES = "uv run pytest --suite docs --suite config --suite pipeline"
# The same suites' `serial` tests (RDM-223), in their own short pass.
DOCS_SERIAL = "uv run pytest --serial --suite docs --suite config --suite pipeline"
DOCS_JOB_RUNS = [
    "uv python install 3.13",
    SYNC,
    "uv run ruff check",
    DOCS_SUITES,
    DOCS_SERIAL,
    SPEC_CHECK,
    "uv run python tools/doc_check.py decisions",
    TRACE_CHECK,
]
OPERATING_SYSTEMS = ["ubuntu-latest", "windows-latest", "macos-latest"]
PYTHONS = ["3.12", "3.13"]
# FT-F1: the only keys a workflow may hold. `shell`, `env`, `working-directory`, `needs`,
# `container` and the trigger filters can each switch a gate off while the `run` lines stay as
# they are, so any key outside these sets fails the check. `concurrency` and `timeout-minutes`
# are here because RDM-225 requires them; each is compared with its exact value.
TOP_KEYS = {"name", "on", "permissions", "concurrency", "defaults", "env", "jobs"}
JOB_KEYS = {"name", "runs-on", "strategy", "env", "steps", "timeout-minutes"}
STEP_KEYS = {"name", "uses", "run", "with"}
# R-25: `with:` keys on `uses:` steps. An action may carry only the keys listed here. Adding a
# key is a deliberate edit of this table, with the reason in a comment. `enable-cache` and
# `cache-dependency-glob` are RDM-225 (6); `workflow_problems` also compares their values.
WITH_KEYS: dict[str, frozenset[str]] = {
    "actions/checkout": frozenset(),
    "astral-sh/setup-uv": frozenset({"enable-cache", "cache-dependency-glob"}),
}
USES_ORDER = ["actions/checkout", "astral-sh/setup-uv"]
TOP_ENV = {"UV_PYTHON_PREFERENCE": "only-managed", "PYTHONUTF8": "1"}
BYPASSES = ("||", "--report-only", "exit 0", "set +e", "continue-on-error", "; true")


@dataclass(frozen=True)
class JobSpec:
    runs: list[str]
    env: dict[str, str]
    runs_on: str  # "${{ matrix.os }}" means the three-by-two matrix


@dataclass(frozen=True)
class WorkflowSpec:
    label: str
    triggers: frozenset[str]
    filter_key: str  # `paths-ignore` for ci.yml, `paths` for docs.yml
    jobs: dict[str, JobSpec]


CI_SPEC = WorkflowSpec(
    "ci.yml",
    frozenset({"push", "pull_request", "workflow_dispatch"}),
    "paths-ignore",
    {
        "test": JobSpec(TEST_JOB_RUNS, {"UV_PYTHON": "${{ matrix.python }}"}, "${{ matrix.os }}"),
        "supply-chain": JobSpec(SUPPLY_CHAIN_JOB_RUNS, {"UV_PYTHON": "3.13"}, "ubuntu-latest"),
    },
)
DOCS_SPEC = WorkflowSpec(
    "docs.yml",
    frozenset({"push", "pull_request"}),
    "paths",
    {"docs": JobSpec(DOCS_JOB_RUNS, {"UV_PYTHON": "3.13"}, "ubuntu-latest")},
)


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
    if re.fullmatch(r"\d+", text):
        return int(text)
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


def _unknown_keys(where: str, mapping: Any, allowed: set[str] | frozenset[str]) -> list[str]:
    """Fail closed: a key outside the fixed set is a problem, whatever it does (FT-F1)."""
    if not isinstance(mapping, dict):
        return [f"{where} is not a mapping"]
    return [f"{where} has the key {key!r}" for key in mapping if key not in allowed]


def _with_problems(job: str, label: str, step: dict[str, Any]) -> list[str]:
    """`with` on a `uses` step is a mapping of scalars whose keys WITH_KEYS lists for the action
    (R-25). An action not in WITH_KEYS may not carry `with`. `setup-uv` must carry exactly
    SETUP_UV_WITH (RDM-225 (6))."""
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


def _trigger_problems(spec: WorkflowSpec, workflow: dict[str, Any]) -> list[str]:
    """RDM-225 (1), (2), (5), (7): the events, the document filter and no `pull_request_target`."""
    triggers = workflow.get("on")
    if not isinstance(triggers, dict):
        return [f"{spec.label}: `on` is not a mapping of events"]
    problems = []
    if "pull_request_target" in triggers:
        problems.append(f"{spec.label} uses pull_request_target")
    problems += _unknown_keys(f"{spec.label}: on", triggers, spec.triggers)
    for event in sorted(spec.triggers - set(triggers)):
        problems.append(f"{spec.label} must run on {event}")
    for event in ("push", "pull_request"):
        if event in triggers and triggers[event] != {spec.filter_key: DOCUMENTS}:
            problems.append(
                f"{spec.label}: on.{event} is {triggers[event]}, expected "
                f"{spec.filter_key} {DOCUMENTS}"
            )
    if "workflow_dispatch" in triggers and triggers["workflow_dispatch"] is not None:
        problems.append(
            f"on.workflow_dispatch must be empty, it holds {triggers['workflow_dispatch']}"
        )
    return problems


def _step_problems(
    spec: WorkflowSpec, name: str, job: dict[str, Any], expected: list[str]
) -> list[str]:
    problems: list[str] = []
    runs, uses = [], []
    for step in job.get("steps") or []:
        label = step.get("name", step.get("uses", step.get("run", "?")))
        problems += _unknown_keys(f"job {name}, step {label!r}", step, STEP_KEYS | {"if"})
        if "continue-on-error" in step:
            problems.append(f"job {name}, step {label!r} has continue-on-error")
        if "if" in step and not (step.get("run") == BUDGET_RUN and step["if"] == BUDGET_IF):
            problems.append(f"job {name}, step {label!r} has if: {step['if']}")
        if step.get("run") == BUDGET_RUN and step.get("if") != BUDGET_IF:
            problems.append(f"job {name}: the budget step must carry if: {BUDGET_IF}")
        if "with" in step and "uses" not in step:
            problems.append(f"job {name}, step {label!r} has `with` on a run step")
        if "run" in step:
            runs.append(step["run"])
            for bypass in BYPASSES:
                if bypass in step["run"]:
                    problems.append(f"job {name}, step {label!r} contains {bypass!r}")
        if "uses" in step:
            uses.append(str(step["uses"]).split("@")[0])
            if "with" in step:
                problems += _with_problems(name, label, step)
            if not re.fullmatch(r"[\w.-]+/[\w.-]+@[0-9a-f]{40}", step["uses"]):
                problems.append(f"job {name}: {step['uses']} is not pinned by a commit hash")
            if step["uses"].startswith("astral-sh/setup-uv@") and step.get("with") != SETUP_UV_WITH:
                problems.append(
                    f"job {name}: setup-uv has with {step.get('with')}, expected {SETUP_UV_WITH}"
                )
    if uses != USES_ORDER:
        problems.append(f"job {name} uses {uses}, expected {USES_ORDER}")
    for command in expected:
        if command not in runs:
            problems.append(f"job {name} lacks the step {command!r}")
    if runs != expected:
        problems.append(f"job {name} runs {runs}, expected {expected}")
    return problems


def _job_problems(spec: WorkflowSpec, name: str, job: Any, want: JobSpec) -> list[str]:
    if not isinstance(job, dict):
        return [f"job {name} is missing"]
    problems = _unknown_keys(f"job {name}", job, JOB_KEYS)
    for forbidden in ("if", "continue-on-error"):
        if forbidden in job:
            problems.append(f"job {name} has {forbidden}")
    if job.get("timeout-minutes") != TIMEOUT_MINUTES:
        problems.append(
            f"job {name}: timeout-minutes is {job.get('timeout-minutes')}, "
            f"expected {TIMEOUT_MINUTES}"
        )
    if job.get("env") != want.env:
        problems.append(f"job {name} env is {job.get('env')}, expected {want.env}")
    if job.get("runs-on") != want.runs_on:
        problems.append(f"job {name} must run on {want.runs_on}, it runs on {job.get('runs-on')}")
    if want.runs_on == "${{ matrix.os }}":
        problems += _unknown_keys(
            f"job {name} strategy", job.get("strategy"), {"fail-fast", "matrix"}
        )
        strategy = job.get("strategy") or {}
        if strategy.get("fail-fast") is not False:
            problems.append(f"job {name} must set strategy.fail-fast: false")
        matrix = strategy.get("matrix") or {}
        if matrix.get("os") != OPERATING_SYSTEMS:
            problems.append(f"matrix os is {matrix.get('os')}, expected {OPERATING_SYSTEMS}")
        if matrix.get("python") != PYTHONS:
            problems.append(f"matrix python is {matrix.get('python')}, expected {PYTHONS}")
        if set(matrix) != {"os", "python"}:
            problems.append(f"matrix holds {sorted(matrix)}: include and exclude are not allowed")
    elif "strategy" in job:
        problems.append(f"job {name} has a strategy")
    return problems + _step_problems(spec, name, job, want.runs)


def _problems(text: str, spec: WorkflowSpec) -> list[str]:
    try:
        workflow = parse_yaml(text)
    except AssertionError as error:
        return [f"{spec.label} cannot be read: {error}"]
    if not isinstance(workflow, dict):
        return [f"{spec.label} is not a mapping"]
    problems = _unknown_keys(spec.label, workflow, TOP_KEYS)
    problems += _trigger_problems(spec, workflow)
    if workflow.get("permissions") != {"contents": "read"}:
        problems.append(f"permissions are {workflow.get('permissions')}, expected contents: read")
    if workflow.get("concurrency") != CONCURRENCY:
        problems.append(f"concurrency is {workflow.get('concurrency')}, expected {CONCURRENCY}")
    if workflow.get("defaults") != {"run": {"shell": "bash"}}:
        problems.append(f"defaults are {workflow.get('defaults')}, expected run.shell: bash")
    if workflow.get("env") != TOP_ENV:
        problems.append(f"the workflow env is {workflow.get('env')}, expected {TOP_ENV}")
    jobs = workflow.get("jobs") or {}
    if set(jobs) != set(spec.jobs):
        problems.append(f"jobs are {sorted(jobs)}, expected {sorted(spec.jobs)}")
    for name, want in spec.jobs.items():
        problems += _job_problems(spec, name, jobs.get(name), want)
    return problems


def workflow_problems(text: str) -> list[str]:
    """Every way `text` fails to be the CI workflow RDM-104, RDM-224 and RDM-225 ask for; empty
    when it is sound."""
    return _problems(text, CI_SPEC)


def docs_workflow_problems(text: str) -> list[str]:
    """Every way `text` fails to be the documents-only workflow of RDM-225 (2)."""
    return _problems(text, DOCS_SPEC)


def _read_only(permissions: Any) -> bool:
    """`read-all`, `{}` or a mapping whose every value is `read` or `none`; never `write-all`."""
    if permissions == "read-all" or permissions == {}:
        return True
    return isinstance(permissions, dict) and all(
        v in ("read", "none") for v in permissions.values()
    )


def token_rule_problems(text: str, label: str) -> list[str]:
    """RDM-225 (7) for any workflow file: read-only `permissions` at the top and in every job,
    every action pinned by a 40-character commit hash, and no `pull_request_target`."""
    try:
        workflow = parse_yaml(text)
    except AssertionError as error:
        return [f"{label} cannot be read: {error}"]
    if not isinstance(workflow, dict):
        return [f"{label} is not a mapping"]
    problems = []
    events = workflow.get("on")
    names = set(events) if isinstance(events, dict | list) else {events}
    if "pull_request_target" in names:
        problems.append(f"{label} uses pull_request_target")
    if "permissions" not in workflow:
        problems.append(f"{label} sets no top-level permissions, which must be read-only")
    elif not _read_only(workflow["permissions"]):
        problems.append(f"{label} permissions are {workflow['permissions']}, expected read-only")
    for name, job in (workflow.get("jobs") or {}).items():
        if not isinstance(job, dict):
            problems.append(f"{label}: job {name} is not a mapping")
            continue
        if "permissions" in job and not _read_only(job["permissions"]):
            problems.append(f"{label}: job {name} widens permissions to {job['permissions']}")
        uses = [job["uses"]] if "uses" in job else []
        uses += [step["uses"] for step in job.get("steps") or [] if "uses" in step]
        for action in uses:
            if not re.fullmatch(r"[\w.-]+/[\w.-]+(/[\w./-]+)?@[0-9a-f]{40}", str(action)):
                problems.append(f"{label}: job {name}: {action} is not pinned by a commit hash")
    return problems


def workflow_dir_problems(directory: Path) -> list[str]:
    """RDM-225 (7) for every workflow file in `directory`, whatever its name (U5-F2). `ci.yml`
    and `docs.yml` are also compared with their own checkers, which hold every clause."""
    problems: list[str] = []
    for path in sorted([*directory.glob("*.yml"), *directory.glob("*.yaml")]):
        text = path.read_text(encoding="utf-8")
        problems += token_rule_problems(text, path.name)
        if path.name == "ci.yml":
            problems += workflow_problems(text)
        elif path.name == "docs.yml":
            problems += docs_workflow_problems(text)
    return problems


def shared_documents_problems(ci_text: str, docs_text: str) -> list[str]:
    """RDM-225: `ci.yml` ignores exactly the documents `docs.yml` runs on, on both events."""
    try:
        ci, docs = parse_yaml(ci_text)["on"], parse_yaml(docs_text)["on"]
        lists = {
            "ci.yml " + event: ci[event]["paths-ignore"] for event in ("push", "pull_request")
        } | {"docs.yml " + event: docs[event]["paths"] for event in ("push", "pull_request")}
    except (AssertionError, KeyError, TypeError) as error:
        return [f"the document lists cannot be read: {error!r}"]
    return [
        f"{where} lists {paths}, not {DOCUMENTS}"
        for where, paths in lists.items()
        if paths != DOCUMENTS
    ]


def _text() -> str:
    return WORKFLOW.read_text(encoding="utf-8")


def _docs_text() -> str:
    return DOCS_WORKFLOW.read_text(encoding="utf-8")


def test_ci_runs_locked_install_and_supply_chain_gates__RDM_104():
    assert workflow_problems(_text()) == []


def test_ci_parser_reads_the_workflow_structure__RDM_104():
    workflow = parse_yaml(_text())
    matrix = workflow["jobs"]["test"]["strategy"]["matrix"]
    assert matrix == {"os": OPERATING_SYSTEMS, "python": PYTHONS}
    names = [s["name"] for s in workflow["jobs"]["supply-chain"]["steps"]]
    assert "Advisory audit" in names and "Trace check" in names
    assert workflow["env"]["PYTHONUTF8"] == "1"  # a quoted scalar loses its quotes


def test_ci_parser_reads_lists_expressions_and_numbers__RDM_225():
    """The parser reads what RDM-225 adds: filter lists, `concurrency` expressions, an `if`
    expression with quotes, an unquoted number and a boolean."""
    workflow = parse_yaml(_text())
    assert workflow["on"]["push"] == {"paths-ignore": DOCUMENTS}
    assert workflow["on"]["workflow_dispatch"] is None
    assert workflow["concurrency"] == CONCURRENCY
    assert workflow["jobs"]["test"]["timeout-minutes"] == 30
    budget = [s for s in workflow["jobs"]["test"]["steps"] if s.get("run") == BUDGET_RUN]
    assert [s["if"] for s in budget] == [BUDGET_IF]
    uv = workflow["jobs"]["supply-chain"]["steps"][1]
    assert uv["with"] == SETUP_UV_WITH
    docs = parse_yaml(_docs_text())
    assert docs["on"]["pull_request"] == {"paths": DOCUMENTS}


def test_ci_documents_list_matches_the_roadmap_text__RDM_225():
    """The list in this file is what RDM-225 says a document is, so the workflows and the
    requirement cannot drift apart unseen."""
    row = next(
        line for line in ROADMAP.read_text(encoding="utf-8").splitlines() if "| RDM-225 |" in line
    )
    assert "files under `docs/` and `.claude/` and the Markdown files at the top" in row
    assert DOCUMENTS == ["docs/**", ".claude/**", "*.md"]


def test_ci_triggers_and_limits__RDM_225():
    """Clauses (1) to (7), each against its own file; the planted copies below show that each
    check fails when its clause is missing."""
    assert workflow_problems(_text()) == []
    assert docs_workflow_problems(_docs_text()) == []
    assert shared_documents_problems(_text(), _docs_text()) == []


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
        "job concurrency": text.replace(
            "  supply-chain:\n", "  supply-chain:\n    concurrency: x\n"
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
        "top-level unknown key": text.replace("permissions:\n", "run-name: x\npermissions:\n", 1),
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
    """The planted variants of the workflow, built once per text of it (I1 Task 13: every
    parametrized case asked for all of them again). Callers do not change the result."""
    return _mutations_of(_text())


@functools.cache
def _mutations_of(text: str) -> dict[str, str]:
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
    uv = (
        "        uses: astral-sh/setup-uv@68559e99cc807c1eb7e9238fd43a15bba460eec2  # v10.3.3\n"
        "        with:\n          enable-cache: true\n          cache-dependency-glob: uv.lock\n"
    )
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
            text.replace(uv, uv + "          version: latest\n", 1),
            "Set up uv",
            "version",
        ),
        "action outside the allow-list": (
            text.replace(uv, uv + "\n" + other, 1),
            "Other",
            "path",
        ),
        "nested mapping": (
            text.replace(uv, uv + "          cache:\n            key: x\n", 1),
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


# --- RDM-225: a planted copy for each clause ---------------------------------------------------

_CI_PATHS = '    paths-ignore:\n      - "docs/**"\n      - ".claude/**"\n      - "*.md"\n'
_DOCS_PATHS = '    paths:\n      - "docs/**"\n      - ".claude/**"\n      - "*.md"\n'
_UV_WITH = "        with:\n          enable-cache: true\n          cache-dependency-glob: uv.lock\n"
_TIMEOUT = "    timeout-minutes: 30\n"
_GROUP = "  group: ${{ github.workflow }}-${{ github.ref }}-${{ github.event_name }}\n"
_BUDGET = (
    "      - name: Test time budget (RDM-224)\n"
    "        if: matrix.os == 'ubuntu-latest' && matrix.python == '3.13'\n"
    "        run: uv run python tools/test_budget.py junit.xml junit-serial.xml --total-limit 300\n"
)
_PINNED = "actions/checkout@3d3c42e5aac5ba805825da76410c181273ba90b1"


def _edit(text: str, old: str, new: str, nth: int | None = None) -> str:
    """Replace every `old` (or only its `nth` occurrence); the planted copy must differ."""
    assert old in text, f"the planted copy's target is not in the workflow: {old!r}"
    if nth is None:
        result = text.replace(old, new)
    else:
        parts = text.split(old)
        assert len(parts) > nth + 1, f"{old!r} occurs fewer than {nth + 1} times"
        result = old.join(parts[: nth + 1]) + new + old.join(parts[nth + 1 :])
    assert result != text
    return result


def _run_line(command: str) -> str:
    return f"        run: {command}\n"


# (id, file, clause, old, new, nth, a fragment the problem list must contain)
_CLAUSES: list[tuple[str, str, str, str, str, int | None, str]] = [
    # (1) ci.yml: the document filter, the matrix and the gates
    ("ci push without paths-ignore", "ci", "1", _CI_PATHS, "", 0, "on.push"),
    ("ci pull_request without paths-ignore", "ci", "1", _CI_PATHS, "", 1, "on.pull_request"),
    ("ci push ignores no .claude", "ci", "1", '      - ".claude/**"\n', "", 0, "on.push"),
    ("ci pull_request ignores no docs", "ci", "1", '      - "docs/**"\n', "", 1, "on.pull_request"),
    ("ci push ignores no Markdown", "ci", "1", '      - "*.md"\n', "", 0, "on.push"),
    (
        "ci push also ignores tests",
        "ci",
        "1",
        '      - "*.md"\n',
        '      - "*.md"\n      - "tests/**"\n',
        0,
        "on.push",
    ),
    ("ci push uses paths", "ci", "1", "    paths-ignore:\n", "    paths:\n", 0, "on.push"),
    (
        "ci pull_request removed",
        "ci",
        "1",
        "  pull_request:\n" + _CI_PATHS,
        "",
        None,
        "pull_request",
    ),
    (
        "ci one operating system",
        "ci",
        "1",
        "os: [ubuntu-latest, windows-latest, macos-latest]",
        "os: [ubuntu-latest]",
        None,
        "matrix os",
    ),
    (
        "ci one python",
        "ci",
        "1",
        'python: ["3.12", "3.13"]',
        'python: ["3.13"]',
        None,
        "matrix python",
    ),
    (
        "ci without lint",
        "ci",
        "1",
        "      - name: Lint\n" + _run_line("uv run ruff check") + "\n",
        "",
        None,
        "'uv run ruff check'",
    ),
    (
        "ci without format",
        "ci",
        "1",
        "      - name: Format\n" + _run_line("uv run ruff format --check") + "\n",
        "",
        None,
        "ruff format",
    ),
    (
        "ci without licence scan in the matrix",
        "ci",
        "1",
        "      - name: Licence scan of this system's packages\n"
        + _run_line("uv run python tools/supply_chain/licence_scan.py")
        + "\n",
        "",
        None,
        "licence_scan",
    ),
    (
        "ci without the parallel run",
        "ci",
        "1",
        "      - name: Tests\n"
        + _run_line('uv run pytest -m "not manual" --junitxml=junit.xml')
        + "\n",
        "",
        None,
        "--junitxml=junit.xml",
    ),
    (
        "ci without the serial pass",
        "ci",
        "1",
        "      - name: Tests, serial pass\n"
        + _run_line('uv run pytest -m "not manual" --serial --junitxml=junit-serial.xml')
        + "\n",
        "",
        None,
        "--serial",
    ),
    (
        "ci probes in parallel",
        "ci",
        "1",
        "pytest -m probe -s -q -n 0",
        "pytest -m probe -s -q",
        None,
        "-m probe",
    ),
    (
        "ci without the probes",
        "ci",
        "1",
        "      - name: Platform probes (output shown)\n"
        + _run_line("uv run pytest -m probe -s -q -n 0"),
        "",
        None,
        "-m probe",
    ),
    (
        "ci without the supply-chain job",
        "ci",
        "1",
        "  supply-chain:\n",
        "  supply-chain-renamed:\n",
        None,
        "supply-chain",
    ),
    (
        "ci without the trace check",
        "ci",
        "1",
        "      # Every M0 requirement must have a passing test (RDM-100, RDM-105).\n"
        "      - name: Trace check\n" + _run_line(TRACE_CHECK),
        "",
        None,
        "trace_check",
    ),
    # RDM-224 (4): the budget step
    ("ci without the budget step", "ci", "224", _BUDGET + "\n", "", None, "test_budget"),
    (
        "ci budget on every leg",
        "ci",
        "224",
        "        if: matrix.os == 'ubuntu-latest' && matrix.python == '3.13'\n",
        "",
        None,
        "budget step must carry",
    ),
    (
        "ci budget on Linux 3.12",
        "ci",
        "224",
        "matrix.python == '3.13'",
        "matrix.python == '3.12'",
        None,
        "budget step must carry",
    ),
    (
        "ci budget limit 600",
        "ci",
        "224",
        "--total-limit 300",
        "--total-limit 600",
        None,
        "test_budget",
    ),
    (
        "ci budget without the serial file",
        "ci",
        "224",
        "junit.xml junit-serial.xml",
        "junit.xml",
        None,
        "test_budget",
    ),
    ("ci budget without a limit", "ci", "224", " --total-limit 300", "", None, "test_budget"),
    # (3) concurrency
    (
        "ci without concurrency",
        "ci",
        "3",
        "concurrency:\n" + _GROUP + "  cancel-in-progress: true\n",
        "",
        None,
        "concurrency",
    ),
    (
        "ci does not cancel",
        "ci",
        "3",
        "cancel-in-progress: true",
        "cancel-in-progress: false",
        None,
        "concurrency",
    ),
    (
        "ci group without the ref",
        "ci",
        "3",
        _GROUP,
        "  group: ${{ github.workflow }}\n",
        None,
        "concurrency",
    ),
    (
        "ci group without the event name",
        "ci",
        "3",
        _GROUP,
        "  group: ${{ github.workflow }}-${{ github.ref }}\n",
        None,
        "concurrency",
    ),
    (
        "ci group without the workflow",
        "ci",
        "3",
        _GROUP,
        "  group: ${{ github.ref }}\n",
        None,
        "concurrency",
    ),
    # (4) time limits
    ("ci test job without a time limit", "ci", "4", _TIMEOUT, "", 0, "timeout-minutes"),
    ("ci supply-chain job without a time limit", "ci", "4", _TIMEOUT, "", 1, "timeout-minutes"),
    (
        "ci test job at 360 minutes",
        "ci",
        "4",
        _TIMEOUT,
        "    timeout-minutes: 360\n",
        0,
        "timeout-minutes",
    ),
    (
        "ci supply-chain job at 31 minutes",
        "ci",
        "4",
        _TIMEOUT,
        "    timeout-minutes: 31\n",
        1,
        "timeout-minutes",
    ),
    # (5) a hand start
    (
        "ci without workflow_dispatch",
        "ci",
        "5",
        "  workflow_dispatch:\n",
        "",
        None,
        "workflow_dispatch",
    ),
    # (6) the uv cache
    ("ci test job without the uv cache", "ci", "6", _UV_WITH, "", 0, "setup-uv"),
    ("ci supply-chain job without the uv cache", "ci", "6", _UV_WITH, "", 1, "setup-uv"),
    (
        "ci cache switched off",
        "ci",
        "6",
        "enable-cache: true",
        "enable-cache: false",
        0,
        "setup-uv",
    ),
    (
        "ci cache without enable-cache",
        "ci",
        "6",
        "          enable-cache: true\n",
        "",
        1,
        "setup-uv",
    ),
    (
        "ci cache keyed on another file",
        "ci",
        "6",
        "cache-dependency-glob: uv.lock",
        "cache-dependency-glob: pyproject.toml",
        0,
        "setup-uv",
    ),
    (
        "ci cache without a key",
        "ci",
        "6",
        "          cache-dependency-glob: uv.lock\n",
        "",
        1,
        "setup-uv",
    ),
    # (7) token, pins, events
    (
        "ci without permissions",
        "ci",
        "7",
        "permissions:\n  contents: read\n",
        "",
        None,
        "permissions",
    ),
    ("ci write permissions", "ci", "7", "contents: read", "contents: write", None, "permissions"),
    (
        "ci pull_request_target",
        "ci",
        "7",
        "  workflow_dispatch:\n",
        "  workflow_dispatch:\n  pull_request_target:\n",
        None,
        "pull_request_target",
    ),
    ("ci unpinned supply-chain action", "ci", "7", _PINNED, "actions/checkout@v7", 1, "not pinned"),
    (
        "ci unpinned by a short hash",
        "ci",
        "7",
        _PINNED,
        "actions/checkout@3d3c42e",
        0,
        "not pinned",
    ),
    # (2) docs.yml: its filter, one Linux job and its gates
    ("docs push without paths", "docs", "2", _DOCS_PATHS, "", 0, "on.push"),
    ("docs pull_request without paths", "docs", "2", _DOCS_PATHS, "", 1, "on.pull_request"),
    ("docs push lacks .claude", "docs", "2", '      - ".claude/**"\n', "", 0, "on.push"),
    ("docs pull_request lacks Markdown", "docs", "2", '      - "*.md"\n', "", 1, "on.pull_request"),
    (
        "docs push also runs on tests",
        "docs",
        "2",
        '      - "*.md"\n',
        '      - "*.md"\n      - "tests/**"\n',
        0,
        "on.push",
    ),
    (
        "docs push uses paths-ignore",
        "docs",
        "2",
        "    paths:\n",
        "    paths-ignore:\n",
        0,
        "on.push",
    ),
    (
        "docs on Windows",
        "docs",
        "2",
        "runs-on: ubuntu-latest",
        "runs-on: windows-latest",
        None,
        "must run on",
    ),
    (
        "docs with a matrix",
        "docs",
        "2",
        "    timeout-minutes: 30\n",
        "    timeout-minutes: 30\n    strategy:\n      matrix:\n        os: [a]\n",
        None,
        "strategy",
    ),
    (
        "docs without lint",
        "docs",
        "2",
        "      - name: Lint\n" + _run_line("uv run ruff check") + "\n",
        "",
        None,
        "ruff check",
    ),
    (
        "docs without the docs suite",
        "docs",
        "2",
        _run_line(DOCS_SUITES),
        _run_line("uv run pytest --suite config --suite pipeline"),
        None,
        "--suite docs",
    ),
    (
        "docs without the config suite",
        "docs",
        "2",
        _run_line(DOCS_SUITES),
        _run_line("uv run pytest --suite docs --suite pipeline"),
        None,
        "--suite config",
    ),
    (
        "docs without the pipeline suite",
        "docs",
        "2",
        _run_line(DOCS_SUITES),
        _run_line("uv run pytest --suite docs --suite config"),
        None,
        "--suite pipeline",
    ),
    (
        "docs runs every suite",
        "docs",
        "2",
        _run_line(DOCS_SUITES),
        _run_line("uv run pytest"),
        None,
        "--suite docs",
    ),
    (
        "docs without the serial pass",
        "docs",
        "2",
        "      - name: Serial pass of the same suites\n" + _run_line(DOCS_SERIAL) + "\n",
        "",
        None,
        "--serial",
    ),
    (
        "docs without the spec check",
        "docs",
        "2",
        "      - name: Spec check\n" + _run_line(SPEC_CHECK) + "\n",
        "",
        None,
        "spec_check",
    ),
    (
        "docs without doc_check decisions",
        "docs",
        "2",
        "      - name: Decision references\n"
        + _run_line("uv run python tools/doc_check.py decisions")
        + "\n",
        "",
        None,
        "doc_check",
    ),
    (
        "docs without the trace check",
        "docs",
        "2",
        "\n      - name: Trace check\n" + _run_line(TRACE_CHECK),
        "",
        None,
        "trace_check",
    ),
    # the shared clauses, in docs.yml
    (
        "docs without concurrency",
        "docs",
        "3",
        "concurrency:\n" + _GROUP + "  cancel-in-progress: true\n",
        "",
        None,
        "concurrency",
    ),
    (
        "docs does not cancel",
        "docs",
        "3",
        "cancel-in-progress: true",
        "cancel-in-progress: false",
        None,
        "concurrency",
    ),
    (
        "docs group without the ref",
        "docs",
        "3",
        _GROUP,
        "  group: ${{ github.workflow }}\n",
        None,
        "concurrency",
    ),
    (
        "docs group without the event name",
        "docs",
        "3",
        _GROUP,
        "  group: ${{ github.workflow }}-${{ github.ref }}\n",
        None,
        "concurrency",
    ),
    ("docs without a time limit", "docs", "4", _TIMEOUT, "", None, "timeout-minutes"),
    (
        "docs at 60 minutes",
        "docs",
        "4",
        _TIMEOUT,
        "    timeout-minutes: 60\n",
        None,
        "timeout-minutes",
    ),
    ("docs without the uv cache", "docs", "6", _UV_WITH, "", None, "setup-uv"),
    (
        "docs cache keyed on another file",
        "docs",
        "6",
        "cache-dependency-glob: uv.lock",
        "cache-dependency-glob: pyproject.toml",
        None,
        "setup-uv",
    ),
    (
        "docs without permissions",
        "docs",
        "7",
        "permissions:\n  contents: read\n",
        "",
        None,
        "permissions",
    ),
    (
        "docs pull_request_target",
        "docs",
        "7",
        "  pull_request:\n",
        "  pull_request_target:\n",
        None,
        "pull_request_target",
    ),
    ("docs unpinned action", "docs", "7", _PINNED, "actions/checkout@v7", None, "not pinned"),
    (
        "docs gets workflow_dispatch",
        "docs",
        "5",
        "  pull_request:\n",
        "  workflow_dispatch:\n  pull_request:\n",
        None,
        "workflow_dispatch",
    ),
]


@pytest.mark.parametrize("case", _CLAUSES, ids=[c[0] for c in _CLAUSES])
def test_ci_workflow_check_refuses_a_missing_clause__RDM_225(case):
    name, which, _clause, old, new, nth, fragment = case
    text, check = (
        (_text(), workflow_problems) if which == "ci" else (_docs_text(), docs_workflow_problems)
    )
    assert check(text) == [], "the unplanted workflow must be sound"
    problems = check(_edit(text, old, new, nth))
    assert problems, name
    assert any(fragment in problem for problem in problems), (name, fragment, problems)
    assert not any("cannot be read" in problem for problem in problems), (name, problems)


def test_ci_and_docs_document_lists_must_match__RDM_225():
    """A list that differs between the files fails the shared check, even where each file is
    internally consistent with the other's mutation."""
    ci, docs = _text(), _docs_text()
    assert shared_documents_problems(ci, docs) == []
    shorter = _edit(ci, '      - ".claude/**"\n', "", 0)
    assert shared_documents_problems(shorter, docs)
    longer = _edit(docs, '      - "*.md"\n', '      - "*.md"\n      - "src/**"\n', 1)
    assert shared_documents_problems(ci, longer)


# --- RDM-225 (7) for every file in .github/workflows/ (U5-F2) ----------------------------------

_THIRD = """name: Release
on:
  push:
    branches: [main]
permissions:
  contents: read
jobs:
  release:
    runs-on: ubuntu-latest
    steps:
      - name: Check out
        uses: actions/checkout@3d3c42e5aac5ba805825da76410c181273ba90b1  # v7.0.1
      - name: Build
        run: echo build
"""


def _third_faults() -> dict[str, tuple[str, str]]:
    """label -> (text of a third workflow, a fragment the problem list must contain)."""
    unpinned = "actions/checkout@3d3c42e5aac5ba805825da76410c181273ba90b1  # v7.0.1"
    assert unpinned in _THIRD
    return {
        "pull_request_target": (
            _THIRD.replace("  push:\n    branches: [main]\n", "  pull_request_target:\n"),
            "pull_request_target",
        ),
        "pull_request_target in a flow list": (
            _THIRD.replace(
                "on:\n  push:\n    branches: [main]\n", "on: [push, pull_request_target]\n"
            ),
            "pull_request_target",
        ),
        "no permissions": (_THIRD.replace("permissions:\n  contents: read\n", ""), "permissions"),
        "write-all": (
            _THIRD.replace("permissions:\n  contents: read\n", "permissions: write-all\n"),
            "permissions",
        ),
        "contents write": (_THIRD.replace("contents: read", "contents: write"), "permissions"),
        "a job widens permissions": (
            _THIRD.replace(
                "    runs-on: ubuntu-latest\n",
                "    runs-on: ubuntu-latest\n    permissions:\n      contents: write\n",
            ),
            "job release",
        ),
        "a job widens to write-all": (
            _THIRD.replace(
                "    runs-on: ubuntu-latest\n",
                "    runs-on: ubuntu-latest\n    permissions: write-all\n",
            ),
            "job release",
        ),
        "unpinned action": (_THIRD.replace(unpinned, "actions/checkout@v4"), "not pinned"),
        "short hash": (_THIRD.replace(unpinned, "actions/checkout@3d3c42e"), "not pinned"),
        "unreadable": (_THIRD + "  bad: [unclosed\n  - x\n", "cannot be read"),
        "unpinned reusable workflow": (
            _THIRD + "  call:\n    uses: some-org/some-repo/.github/workflows/x.yml@main\n",
            "not pinned",
        ),
    }


def test_the_workflows_directory_holds_only_checked_files__RDM_225():
    """Every workflow in the directory passes the clause (7) checks, and so do the two named
    files in full."""
    assert workflow_dir_problems(WORKFLOWS) == []
    names = {p.name for p in WORKFLOWS.iterdir()}
    assert {"ci.yml", "docs.yml"} <= names


@pytest.mark.parametrize("fault", sorted(_third_faults()))
@pytest.mark.parametrize("extension", ["yml", "yaml"])
def test_a_third_workflow_with_a_token_fault_is_refused__RDM_225(tmp_path, fault, extension):
    """U5-F2: a workflow other than ci.yml and docs.yml, with `pull_request_target`, a
    permission wider than read, or an action not pinned by a 40-character hash, is refused."""
    for source in (WORKFLOW, DOCS_WORKFLOW):
        (tmp_path / source.name).write_text(source.read_text(encoding="utf-8"), encoding="utf-8")
    (tmp_path / f"release.{extension}").write_text(_THIRD, encoding="utf-8")
    assert workflow_dir_problems(tmp_path) == [], "the unplanted third workflow must be sound"
    text, fragment = _third_faults()[fault]
    assert text != _THIRD
    (tmp_path / f"release.{extension}").write_text(text, encoding="utf-8")
    problems = workflow_dir_problems(tmp_path)
    assert any(fragment in p and f"release.{extension}" in p for p in problems), (fault, problems)
