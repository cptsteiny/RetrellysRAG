"""Shared pytest configuration for the RetrellysRAG test suite.

Suites, the parallel run and the serial pass (spec 16 RDM-222 to RDM-224, I1 plan choices 1
to 3, 7 and 8):

- `SUITE_TABLE` maps each test directory to its suite; a test file in a directory the table
  does not name fails collection. In `tests/storage` the `process` marker splits
  `storage-process` from `storage-core`. `--suite <name>` (repeatable) selects suites.
- `uv run pytest` runs on parallel workers (`-n auto --dist worksteal` in `addopts`, at most
  `MAX_WORKERS`) and leaves out tests marked `serial`; `--serial` runs only those, in this
  process. `-n 0` runs in process for debugging.
- Reviewer probe directories `tests/_review_*` are collected only when named on the command
  line.
- The RDM-102 skip guard fails the session when a test under `HARNESS_PATHS` is skipped.
- A storage test without the `process` marker that starts a process, a lease heartbeat or the
  worker loop fails, naming itself.
- Each test's suite and markers go to `item.user_properties`, which the JUnit file carries.

This file imports nothing from the `tests` package, so a planted project can copy it
(`tests/support/planted.py`).
"""

from __future__ import annotations

import os
import sys
import threading
from collections.abc import Generator, Iterator
from pathlib import Path

import pytest

SUITES = ("docs", "config", "storage-core", "storage-process", "interfaces", "pipeline")

# Each test directory, relative to the rootdir, and its suite (RDM-222). `storage` is split
# by the `process` marker. A new test directory is added here with its first test.
SUITE_TABLE = {
    "tests": "docs",
    "tests/docs": "docs",
    "tests/tools": "docs",
    "tests/config": "config",
    "tests/storage": "storage",
    "tests/api": "interfaces",
    "tests/api/conformance": "interfaces",
    "tests/cli": "interfaces",
    "tests/plugin": "interfaces",
    "tests/support": "interfaces",
    "tests/ingest": "pipeline",
    "tests/tiers": "pipeline",
    "tests/model": "pipeline",
    "tests/platform": "pipeline",
}

PROBE_PREFIX = "_review_"
PROBE_SUITE = "review-probe"  # not one of the six: `--suite` never selects a probe
OUTSIDE_SUITE = "outside-tests"  # a path outside the table's tree, named on the command line
MAX_WORKERS = 8  # [CAL] RDM-223
HARNESS_PATHS = ("tests/cli", "tests/api/conformance", "tests/support")  # RDM-102
GUARD_PREFIX = "RDM-102 skip under a harness path: "


def pytest_addoption(parser: pytest.Parser) -> None:
    parser.addoption(
        "--run-manual",
        action="store_true",
        default=False,
        help="run tests marked manual (checks on a real machine, run after asking the owner)",
    )
    parser.addoption(
        "--suite",
        action="append",
        choices=SUITES,
        default=[],
        help="run only the tests of this suite; repeat for several (RDM-222)",
    )
    parser.addoption(
        "--serial",
        action="store_true",
        default=False,
        help="run only the tests marked serial, in this process (RDM-223)",
    )


@pytest.hookimpl(tryfirst=True)
def pytest_cmdline_main(config: pytest.Config) -> None:
    """`--serial` forces an in-process run before xdist reads `-n` (choice 2)."""
    if config.getoption("--serial") and hasattr(config.option, "numprocesses"):
        config.option.numprocesses = 0
        config.option.dist = "no"


def _cores() -> int:
    import psutil

    return psutil.cpu_count(logical=False) or os.cpu_count() or 1


@pytest.hookimpl(optionalhook=True)
def pytest_xdist_auto_num_workers(config: pytest.Config | None) -> int:
    """`-n auto`: one worker per core up to `MAX_WORKERS`; the xdist variable wins."""
    chosen = os.environ.get("PYTEST_XDIST_AUTO_NUM_WORKERS", "")
    if chosen.strip().isdigit() and int(chosen) > 0:
        return int(chosen)
    return min(_cores(), MAX_WORKERS)


def pytest_configure(config: pytest.Config) -> None:
    config.addinivalue_line(
        "markers", 'req(*ids): requirement IDs the test verifies, for example req("STO-166")'
    )
    config.stash[_SKIPPED] = {}
    _STATE["config"] = config
    sys.addaudithook(_audit)


# --- suites and selection -------------------------------------------------------------------


def _relative_dir(path: Path, rootdir: Path) -> str | None:
    try:
        return path.parent.relative_to(rootdir).as_posix()
    except ValueError:
        return None


def _is_probe(rel_dir: str) -> bool:
    return any(part.startswith(PROBE_PREFIX) for part in rel_dir.split("/"))


def pytest_ignore_collect(collection_path: Path, config: pytest.Config) -> bool | None:
    """A probe directory is left out of every run that does not name it (CH-014).

    pytest does not ask this hook about a path named on the command line or about a parent of
    one, so `uv run pytest tests/_review_x` (or a file in it) still collects the probe.
    """
    if collection_path.name.startswith(PROBE_PREFIX):
        return True
    return None


class _UnlistedModule(pytest.File):
    """Stands in for a test module whose directory the suite table does not name."""

    def collect(self) -> Iterator[pytest.Item]:
        raise self.CollectError(
            f"{self.nodeid}: its directory is not in the suite table of tests/conftest.py "
            "(SUITE_TABLE); add the directory with its suite (RDM-222)"
        )


@pytest.hookimpl(tryfirst=True)
def pytest_pycollect_makemodule(module_path: Path, parent: pytest.Collector) -> pytest.File | None:
    rel_dir = _relative_dir(module_path, parent.config.rootpath)
    if rel_dir is None or rel_dir in SUITE_TABLE or _is_probe(rel_dir):
        return None
    return _UnlistedModule.from_parent(parent, path=module_path)


def _suite_of(item: pytest.Item) -> str:
    rel_dir = _relative_dir(item.path, item.config.rootpath) or ""
    if _is_probe(rel_dir):
        return PROBE_SUITE
    suite = SUITE_TABLE.get(rel_dir, OUTSIDE_SUITE)
    if suite == "storage":
        return "storage-process" if item.get_closest_marker("process") else "storage-core"
    return suite


def pytest_collection_modifyitems(config: pytest.Config, items: list[pytest.Item]) -> None:
    # JUnit properties (choice 8); the suite is also what `--suite` selects on.
    for item in items:
        item.user_properties.append(("suite", _suite_of(item)))
        names = sorted({mark.name for mark in item.iter_markers()})
        item.user_properties.append(("markers", ",".join(names)))

    wanted = set(config.getoption("--suite"))
    serial = config.getoption("--serial")
    keep: list[pytest.Item] = []
    drop: list[pytest.Item] = []
    for item in items:
        suite = dict(item.user_properties)["suite"]
        selected = (not wanted or suite in wanted) and (
            bool(item.get_closest_marker("serial")) == serial
        )
        (keep if selected else drop).append(item)
    if drop:
        config.hook.pytest_deselected(items=drop)
        items[:] = keep

    if config.getoption("--run-manual"):
        return
    skip_manual = pytest.mark.skip(reason="manual test; pass --run-manual to run it")
    for item in items:
        if "manual" in item.keywords:
            item.add_marker(skip_manual)


# --- RDM-102: no skip under the harness paths (choice 7) ------------------------------------

_SKIPPED = pytest.StashKey[dict[str, str]]()
_STATE: dict[str, pytest.Config] = {}


def _harness(nodeid: str) -> bool:
    return any(nodeid == p or nodeid.startswith(p + "/") for p in HARNESS_PATHS)


def _reason(report: pytest.TestReport | pytest.CollectReport) -> str:
    longrepr = report.longrepr
    if isinstance(longrepr, tuple) and len(longrepr) == 3:
        return str(longrepr[2]).removeprefix("Skipped: ")
    return str(longrepr)


def _record_skip(report: pytest.TestReport | pytest.CollectReport) -> None:
    config = _STATE.get("config")
    if config is None or hasattr(config, "workerinput"):
        return  # an xdist worker: its controller sees the same report
    if report.skipped and _harness(report.nodeid):
        config.stash[_SKIPPED].setdefault(report.nodeid, _reason(report))


def pytest_runtest_logreport(report: pytest.TestReport) -> None:
    # Runs on the xdist controller for every worker's report, and in an in-process run.
    _record_skip(report)


def pytest_collectreport(report: pytest.CollectReport) -> None:
    # A skip at collection (a module-level `importorskip`); xdist forwards skipped reports.
    _record_skip(report)


def pytest_sessionfinish(session: pytest.Session, exitstatus: int) -> None:
    if session.config.stash[_SKIPPED] and session.exitstatus in (
        pytest.ExitCode.OK,
        pytest.ExitCode.NO_TESTS_COLLECTED,
    ):
        session.exitstatus = pytest.ExitCode.TESTS_FAILED


def pytest_terminal_summary(terminalreporter: pytest.TerminalReporter) -> None:
    skipped = terminalreporter.config.stash[_SKIPPED]
    if not skipped:
        return
    terminalreporter.section("RDM-102: the harness tests must run unskipped", red=True)
    for nodeid, reason in sorted(skipped.items()):
        terminalreporter.write_line(f"{GUARD_PREFIX}{nodeid} ({reason})")


# --- storage tests that start processes need the `process` marker ---------------------------


class ProcessMarkerMissing(Exception):
    """A storage test without the `process` marker started a process, heartbeat or loop."""


_GUARD: dict[str, str | None] = {"nodeid": None}
_SEEN = pytest.StashKey[list[str]]()
_GUARD_SEEN: list[str] = []  # the running guarded test's violations
_LAUNCH_EVENTS = frozenset(
    {
        "subprocess.Popen",
        "os.system",
        "os.posix_spawn",
        "os.spawn",
        "os.fork",
        "os.forkpty",
        "os.exec",
        "os.startfile",
    }
)


def _violation(what: str) -> ProcessMarkerMissing:
    message = (
        f"{_GUARD['nodeid']} starts {what} without the `process` marker; mark it "
        "`@pytest.mark.process` (RDM-222, storage-process)"
    )
    _GUARD_SEEN.append(message)
    return ProcessMarkerMissing(message)


def _audit(event: str, args: tuple[object, ...]) -> None:
    if _GUARD["nodeid"] is not None and event in _LAUNCH_EVENTS:
        raise _violation(f"a process ({event})")


@pytest.fixture(autouse=True)
def _process_marker_guard(
    request: pytest.FixtureRequest, monkeypatch: pytest.MonkeyPatch
) -> Iterator[None]:
    node = request.node
    rel_dir = _relative_dir(node.path, node.config.rootpath) or ""
    if not (rel_dir == "tests/storage" or rel_dir.startswith("tests/storage/")) or (
        node.get_closest_marker("process")
    ):
        yield
        return

    from retrellysrag.storage import worker

    start = threading.Thread.start

    def guarded_start(thread: threading.Thread) -> None:
        if (thread.name or "").startswith("lease-heartbeat"):
            raise _violation("a lease heartbeat")
        start(thread)

    def guarded_run(*args: object, **kwargs: object) -> object:
        raise _violation("the worker loop")

    monkeypatch.setattr(threading.Thread, "start", guarded_start)
    monkeypatch.setattr(worker._Runner, "run", guarded_run)
    _GUARD_SEEN.clear()
    node.stash[_SEEN] = _GUARD_SEEN
    _GUARD["nodeid"] = node.nodeid
    try:
        yield
    finally:
        _GUARD["nodeid"] = None
        node.stash[_SEEN] = list(_GUARD_SEEN)


@pytest.hookimpl(wrapper=True)
def pytest_runtest_makereport(
    item: pytest.Item, call: pytest.CallInfo[None]
) -> Generator[None, pytest.TestReport, pytest.TestReport]:
    report = yield
    seen = item.stash.get(_SEEN, [])
    if call.when == "call" and report.passed and seen:
        # The guard raised where a test caught it (a background thread): still a failure.
        report.outcome = "failed"
        report.longrepr = "\n".join(seen)
    return report


@pytest.fixture
def data_home(tmp_path: Path) -> Path:
    """A data home path holding a space and a non-ASCII character (macOS audit T5).

    Nothing is created inside it; the directory itself does not exist yet.
    """
    return tmp_path / "data home é"
