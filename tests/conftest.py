"""Shared pytest configuration for the RetrellysRAG test suite.

Suites, the parallel run and the serial pass (spec 16 RDM-222 to RDM-224, I1 plan choices 1
to 3, 7 and 8):

- `SUITE_TABLE` maps each test directory to its suite; a test file in a directory the table
  does not name fails collection. In `tests/storage` the `process` marker splits
  `storage-process` from `storage-core`. `--suite <name>` (repeatable) selects suites. The
  options themselves are registered by `tests/suite_options.py`, a plugin `addopts` loads with
  `-p`, so pytest knows them before it parses the command line (U2-F1).
- `uv run pytest` runs on parallel workers (`-n auto --dist worksteal` in `addopts`, one per
  logical core up to `MAX_WORKERS`) and leaves out tests marked `serial`; `--serial` runs only
  those, in this process. `-n 0` runs in process for debugging. A run whose collected tests
  the suite or serial selection removed entirely passes (U2-F2).
- Reviewer probe directories `tests/_review_*` are collected only when named on the command
  line.
- The RDM-102 skip guard fails the session when a test under `HARNESS_PATHS` is skipped.
- A storage test without the `process` marker that starts a process (`subprocess`, `os`,
  `multiprocessing`), a lease heartbeat or the worker loop fails, naming itself.
- Each test's suite and markers go to `item.user_properties`, which the JUnit file carries.
- A test that leaves the process's logging set-up changed (the log record factory, a filter on
  `logging.lastResort` or on a handler pytest keeps on the root, an `addHandler` wrapper on the
  root or `retrellysrag` logger: what an entry point's `setup_logging` installs) errors at
  teardown, and the state is put back (SEC-082 review U7-F2).

This file imports nothing from the `tests` package, so a planted project can copy it with the
other top-level modules of `tests/` (`tests/support/planted.py`).
"""

from __future__ import annotations

import os
import sys
import threading
from collections.abc import Generator, Iterator
from pathlib import Path

import pytest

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
    "tests/ingest/parsers": "pipeline",
    "tests/security": "pipeline",
    "tests/models": "pipeline",
    "tests/tiers": "pipeline",
    "tests/model": "pipeline",
    "tests/platform": "pipeline",
}

PROBE_PREFIX = "_review_"
PROBE_SUITE = "review-probe"  # not one of the six: `--suite` never selects a probe
OUTSIDE_SUITE = "outside-tests"  # a path outside the table's tree, named on the command line
MAX_WORKERS = 8  # [CAL] RDM-223: one worker per logical core up to this
HARNESS_PATHS = ("tests/cli", "tests/api/conformance", "tests/support")  # RDM-102
GUARD_PREFIX = "RDM-102 skip under a harness path: "


@pytest.hookimpl(tryfirst=True)
def pytest_cmdline_main(config: pytest.Config) -> None:
    """`--serial` forces an in-process run before xdist reads `-n` (choice 2)."""
    if config.getoption("--serial") and hasattr(config.option, "numprocesses"):
        config.option.numprocesses = 0
        config.option.dist = "no"


def _logical_cores() -> int:
    """Logical cores: a 4-vCPU runner with 2 physical cores counts 4 (U2-F6)."""
    import psutil

    return psutil.cpu_count(logical=True) or os.cpu_count() or 1


@pytest.hookimpl(optionalhook=True)
def pytest_xdist_auto_num_workers(config: pytest.Config | None) -> int:
    """`-n auto`: one worker per logical core up to `MAX_WORKERS`. `-n logical` asks for every
    logical core, uncapped. `PYTEST_XDIST_AUTO_NUM_WORKERS` wins over both, `0` (in process)
    included, as in xdist's own hook (U2-F10)."""
    chosen = os.environ.get("PYTEST_XDIST_AUTO_NUM_WORKERS", "").strip()
    if chosen.isdigit():
        return int(chosen)
    cores = _logical_cores()
    if getattr(getattr(config, "option", None), "numprocesses", None) == "logical":
        return cores
    return min(cores, MAX_WORKERS)


def pytest_configure(config: pytest.Config) -> None:
    config.addinivalue_line(
        "markers", 'req(*ids): requirement IDs the test verifies, for example req("STO-166")'
    )
    config.stash[_SKIPPED] = {}
    config.stash[_SELECTED_NONE] = False
    # A plugin object, not module hooks: a conftest's hooks are filtered by path, and a skip
    # raised by a harness directory's conftest did not reach them in process (U2-F5).
    config.pluginmanager.register(_SkipRecorder(config), "rdm102-skip-recorder")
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
        config.stash[_SELECTED_NONE] = not keep

    if config.getoption("--run-manual"):
        return
    skip_manual = pytest.mark.skip(reason="manual test; pass --run-manual to run it")
    for item in items:
        if "manual" in item.keywords:
            item.add_marker(skip_manual)


# --- RDM-102: no skip under the harness paths (choice 7) ------------------------------------

_SKIPPED = pytest.StashKey[dict[str, str]]()
# True when the suite or serial selection removed every collected test (U2-F2).
_SELECTED_NONE = pytest.StashKey[bool]()


def _harness(nodeid: str) -> bool:
    return any(nodeid == p or nodeid.startswith(p + "/") for p in HARNESS_PATHS)


def _reason(report: pytest.TestReport | pytest.CollectReport) -> str:
    longrepr = report.longrepr
    if isinstance(longrepr, tuple) and len(longrepr) == 3:
        return str(longrepr[2]).removeprefix("Skipped: ")
    return str(longrepr)


class _SkipRecorder:
    """Records each skipped report under `HARNESS_PATHS`. Registered on the plugin manager in
    `pytest_configure`, so its hooks see every report, whatever the path."""

    def __init__(self, config: pytest.Config) -> None:
        self.config = config

    def _record(self, report: pytest.TestReport | pytest.CollectReport) -> None:
        if hasattr(self.config, "workerinput"):
            return  # an xdist worker: its controller sees the same report
        if report.skipped and _harness(report.nodeid):
            self.config.stash[_SKIPPED].setdefault(report.nodeid, _reason(report))

    def pytest_runtest_logreport(self, report: pytest.TestReport) -> None:
        # Runs on the xdist controller for every worker's report, and in an in-process run.
        self._record(report)

    def pytest_collectreport(self, report: pytest.CollectReport) -> None:
        # A skip at collection (a module-level `importorskip`, a skip in a directory's
        # conftest); xdist forwards skipped reports.
        self._record(report)


def pytest_sessionfinish(session: pytest.Session, exitstatus: int) -> None:
    config = session.config
    if config.stash[_SKIPPED]:
        if session.exitstatus in (pytest.ExitCode.OK, pytest.ExitCode.NO_TESTS_COLLECTED):
            session.exitstatus = pytest.ExitCode.TESTS_FAILED
    elif (
        session.exitstatus == pytest.ExitCode.NO_TESTS_COLLECTED
        and config.stash.get(_SELECTED_NONE, False)
        and config.args_source == pytest.Config.ArgsSource.TESTPATHS
    ):
        # A whole-tree pass collected tests and `--suite` or `--serial` selected none of them:
        # nothing failed, so the pass passes ("both runs pass", RDM-223). A path or node ID
        # named on the command line that runs nothing still exits 5 (U2B-F1).
        session.exitstatus = pytest.ExitCode.OK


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
        "_winapi.CreateProcess",  # Windows: `multiprocessing` and `subprocess` both end here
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

    import multiprocessing.process

    from retrellysrag.storage import lease, worker

    start = threading.Thread.start
    # The heartbeat is the thread whose target is this method (U2-F3); its name is a second
    # sign. A rename of the method makes this line fail for every unmarked storage test.
    heartbeat_loop = lease.WorkerLease._heartbeat_loop

    def guarded_start(thread: threading.Thread) -> None:
        # `_target` is set by `Thread.__init__` and deleted once the thread has run (U2B-F2).
        target = getattr(getattr(thread, "_target", None), "__func__", None)
        if target is heartbeat_loop or (thread.name or "").startswith("lease-heartbeat"):
            raise _violation("a lease heartbeat")
        start(thread)

    def guarded_process_start(process: object) -> None:
        # Every start method on every system: `spawn` and `forkserver` start their child
        # through `_posixsubprocess`, which raises no audit event of `_LAUNCH_EVENTS` (U2-F4).
        raise _violation(f"a process ({type(process).__name__}.start)")

    def guarded_run(*args: object, **kwargs: object) -> object:
        raise _violation("the worker loop")

    monkeypatch.setattr(threading.Thread, "start", guarded_start)
    monkeypatch.setattr(multiprocessing.process.BaseProcess, "start", guarded_process_start)
    monkeypatch.setattr(worker._Runner, "run", guarded_run)
    _GUARD_SEEN.clear()
    node.stash[_SEEN] = _GUARD_SEEN
    _GUARD["nodeid"] = node.nodeid
    try:
        yield
    finally:
        _GUARD["nodeid"] = None
        node.stash[_SEEN] = list(_GUARD_SEEN)


# --- logging state an entry point's set-up changes ----------------------------------------


@pytest.fixture(autouse=True)
def _logging_state_guard() -> Iterator[None]:
    """Fail a test that leaves the logging set-up changed, and put it back, so a later test in
    the same worker does not run under it."""
    import logging

    loggers = (logging.getLogger(), logging.getLogger("retrellysrag"))
    factory = logging.getLogRecordFactory()
    last_resort = logging.lastResort
    handlers = list(loggers[0].handlers)
    if last_resort is not None:
        handlers.append(last_resort)
    filters = [list(h.filters) for h in handlers]
    wrapped = ["addHandler" in vars(lg) for lg in loggers]
    yield
    changed: list[str] = []
    if logging.getLogRecordFactory() is not factory:
        changed.append("the log record factory")
        logging.setLogRecordFactory(factory)
    if logging.lastResort is not last_resort:
        changed.append("logging.lastResort")
        logging.lastResort = last_resort
    for handler, before in zip(handlers, filters, strict=True):
        if handler.filters != before:
            changed.append(f"the filters of {handler!r}")
            handler.filters[:] = before
    for lg, had in zip(loggers, wrapped, strict=True):
        if ("addHandler" in vars(lg)) != had:
            changed.append(f"the `addHandler` of logger {lg.name!r}")
            if not had:
                vars(lg).pop("addHandler", None)
    if changed:
        pytest.fail("the test left the logging set-up changed: " + "; ".join(changed))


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
