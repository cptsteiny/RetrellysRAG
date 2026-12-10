"""Capability suites, the parallel run and the serial pass (RDM-222, RDM-223; RDM-102's guard).

Each test except the whole-tree one runs pytest in a planted project that copies the real
`tests/conftest.py` and the real pytest section of `pyproject.toml`
(`tests/support/planted.py`), with an explicit `-n 0` or `-n 2` where the test runs tests.
"""

from __future__ import annotations

import os
import xml.etree.ElementTree as ET
from pathlib import Path

import pytest

from tests.support.planted import REPO_ROOT, Run, plant, run_pytest, support_files

SUITES = ("docs", "config", "storage-core", "storage-process", "interfaces", "pipeline")

# The suite each directory belongs to, as spec 16 RDM-222 describes the suites. The planted
# project has one file per directory; `tests/storage` holds one test of each storage suite.
PLANTED_DIRS = {
    "tests": "docs",
    "tests/docs": "docs",
    "tests/tools": "docs",
    "tests/config": "config",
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

PLAIN = "def test_plain():\n    pass\n"
SERIAL = "import pytest\n\n\n@pytest.mark.serial\ndef test_serial():\n    pass\n"


def _file_name(directory: str) -> str:
    return directory.replace("/", "_") + "_x"


def suites_project(root: Path) -> tuple[Path, dict[str, str], set[str]]:
    """A planted project with a plain test in every directory, a serial test in two suites,
    and storage tests of both storage suites. Returns the root, each test's expected suite,
    and the IDs of the serial tests."""
    files: dict[str, str] = {}
    expected: dict[str, str] = {}
    for directory, suite in PLANTED_DIRS.items():
        rel = f"{directory}/test_{_file_name(directory)}.py"
        files[rel] = PLAIN
        expected[f"{rel}::test_plain"] = suite
    cli = "tests/cli/test_cli_serial.py"
    files[cli] = SERIAL
    expected[f"{cli}::test_serial"] = "interfaces"
    storage = "tests/storage/test_storage_x.py"
    files[storage] = """
        import pytest


        def test_core():
            pass


        @pytest.mark.process
        def test_process():
            pass


        @pytest.mark.process
        @pytest.mark.serial
        def test_process_serial():
            pass
        """
    expected[f"{storage}::test_core"] = "storage-core"
    expected[f"{storage}::test_process"] = "storage-process"
    expected[f"{storage}::test_process_serial"] = "storage-process"
    serial = {f"{cli}::test_serial", f"{storage}::test_process_serial"}
    return plant(root, files), expected, serial


# --- RDM-222: capability suites -------------------------------------------------------------


@pytest.mark.serial
@pytest.mark.timeout(600)
@pytest.mark.slow
def test_every_test_is_in_exactly_one_suite__RDM_222(tmp_path: Path) -> None:
    """Every item the real tree collects, with no marker deselected, carries one suite."""
    probe = tmp_path / "suite_probe.py"
    probe.write_text(
        "import pytest\n\n"
        "SEEN = {}\n\n"
        "def pytest_deselected(items):\n"
        "    for item in items:\n"
        "        SEEN[item.nodeid] = item\n\n"
        "@pytest.hookimpl(trylast=True)\n"
        "def pytest_collection_finish(session):\n"
        "    for item in session.items:\n"
        "        SEEN[item.nodeid] = item\n"
        "    for nodeid, item in sorted(SEEN.items()):\n"
        "        suites = [v for k, v in item.user_properties if k == 'suite']\n"
        "        marks = sorted({m.name for m in item.iter_markers()})\n"
        "        print('SUITE-PROBE', nodeid, '|', ','.join(suites), '|', ','.join(marks))\n",
        encoding="utf-8",
    )
    run = run_pytest(
        REPO_ROOT,
        "--collect-only",
        "-q",
        "-n",
        "0",
        "-m",
        "",
        "-p",
        "suite_probe",
        env={"PYTHONPATH": str(tmp_path)},
        timeout=540,
    )
    assert run.code == 0, run.out[-3000:]
    rows = run.lines_with("SUITE-PROBE ")
    assert len(rows) > 1500, run.out[-3000:]  # the whole tree, every marker included
    wrong = []
    for row in rows:
        nodeid, suites, marks = (part.strip() for part in row.split("|"))
        names = suites.split(",") if suites else []
        if len(names) != 1 or names[0] not in SUITES:
            wrong.append(row)
        elif nodeid.startswith("tests/storage/"):
            want = "storage-process" if "process" in marks.split(",") else "storage-core"
            if names[0] != want:
                wrong.append(row)
    assert wrong == [], wrong[:20]
    seen = {row.split("|")[1].strip() for row in rows}
    assert seen == set(SUITES)
    # RDM-222 puts the test harness in `interfaces`, its RDM-102 test included (U2-F9).
    harness = [r for r in rows if "::test_harness_runs_unskipped_on_this_system__RDM_102" in r]
    assert [r.split("|")[1].strip() for r in harness] == ["interfaces"], harness


@pytest.mark.slow
def test_suite_option_selects_exactly_its_tests__RDM_222(tmp_path: Path) -> None:
    """Each `--suite <name>`, value after a space, from a root that holds `docs/` (U2-F1)."""
    root, expected, serial = suites_project(tmp_path)
    assert (root / "docs").is_dir()
    for suite in SUITES:
        run = run_pytest(root, "--collect-only", "-q", "-n", "0", "--suite", suite)
        assert run.code == 0, run.out
        want = sorted(i for i, s in expected.items() if s == suite and i not in serial)
        assert sorted(run.collected()) == want, (suite, run.out)
    run = run_pytest(
        root, "--collect-only", "-q", "-n", "0", "--suite", "config", "--suite", "pipeline"
    )
    assert run.code == 0, run.out
    want = sorted(i for i, s in expected.items() if s in ("config", "pipeline") and i not in serial)
    assert sorted(run.collected()) == want, run.out
    for args in (
        ("--suite", "config", "--suite", "docs", "-n", "0"),
        ("--suite", "docs", "-n", "0"),
    ):
        run = run_pytest(root, "--collect-only", "-q", *args)
        assert run.code == 0, (args, run.out)
        names = {"config", "docs"} if "config" in args else {"docs"}
        want = sorted(i for i, s in expected.items() if s in names and i not in serial)
        assert sorted(run.collected()) == want, (args, run.out)
    run = run_pytest(
        root,
        "--collect-only",
        "-q",
        "--serial",
        "--suite",
        "interfaces",
        "--suite",
        "storage-process",
    )
    assert run.code == 0, run.out
    assert sorted(run.collected()) == sorted(serial), run.out
    run = run_pytest(root, "--collect-only", "-q", "-n", "0", "--suite", "nonesuch")
    assert run.code != 0, run.out


@pytest.mark.slow
def test_unknown_directory_fails_collection__RDM_222(tmp_path: Path) -> None:
    root = plant(
        tmp_path,
        {
            "tests/docs/test_known.py": PLAIN,
            "tests/newdir/test_new.py": PLAIN,
            "tests/storage/sub/test_nested.py": PLAIN,
        },
    )
    for workers in ("0", "2"):
        run = run_pytest(root, "-q", "-n", workers)
        assert run.code != 0, run.out
        errors = run.lines_with("ERROR ")
        assert any("tests/newdir/test_new.py" in e for e in errors), run.out
        assert any("tests/storage/sub/test_nested.py" in e for e in errors), run.out
        assert not any("test_known.py" in e for e in errors), run.out
        assert "not in the suite table" in run.out, run.out


@pytest.mark.slow
def test_review_probe_directory_is_not_collected__RDM_222(tmp_path: Path) -> None:
    root = plant(
        tmp_path,
        {
            "tests/docs/test_known.py": PLAIN,
            "tests/_review_x/test_p.py": "def test_probe():\n    pass\n",
        },
    )
    plain = run_pytest(root, "-q", "-rA", "-n", "0")
    assert plain.code == 0, plain.out
    assert plain.passed() == ["tests/docs/test_known.py::test_plain"], plain.out
    for named in ("tests/_review_x", "tests/_review_x/test_p.py"):
        probe = run_pytest(root, named, "-q", "-rA", "-n", "0")
        assert probe.code == 0, probe.out
        assert probe.passed() == ["tests/_review_x/test_p.py::test_probe"], probe.out


# --- RDM-223: the parallel run and the serial pass ------------------------------------------


@pytest.mark.slow
def test_parallel_and_serial_runs_cover_every_test_once__RDM_223(tmp_path: Path) -> None:
    root, expected, serial = suites_project(tmp_path)

    def both(*extra: str) -> tuple[list[str], list[str]]:
        parallel = run_pytest(root, "-q", "-rA", "-n", "2", *extra)
        assert parallel.code == 0, parallel.out
        alone = run_pytest(root, "-q", "-rA", "--serial", *extra)
        assert alone.code == 0, alone.out
        return parallel.passed(), alone.passed()

    parallel, alone = both()
    assert len(parallel) == len(set(parallel)) and len(alone) == len(set(alone))
    assert set(alone) == serial
    assert not set(parallel) & set(alone)
    assert sorted(parallel + alone) == sorted(expected)

    parallel, alone = both("--suite", "interfaces")
    assert not set(parallel) & set(alone)
    assert sorted(parallel + alone) == sorted(i for i, s in expected.items() if s == "interfaces")
    assert alone == ["tests/cli/test_cli_serial.py::test_serial"]


@pytest.mark.slow
def test_a_pass_with_nothing_selected_passes__RDM_223(tmp_path: Path) -> None:
    """A `--serial` pass whose suites hold no `serial` test exits 0, so "both runs pass" can
    hold for every suite (U2-F2). A project that collects nothing at all still exits 5."""
    root = plant(tmp_path / "p", {"tests/config/test_c.py": PLAIN, "tests/cli/test_s.py": SERIAL})
    for args in (("--suite", "config", "--serial"), ("--serial", "--suite", "config", "-n", "0")):
        run = run_pytest(root, "-q", "-rA", *args)
        assert run.code == 0, (args, run.out)
        assert run.passed() == [], run.out
        assert "2 deselected" in run.out, run.out  # one by suite, one by serial
    run = run_pytest(root, "-q", "-rA", "--serial")
    assert run.code == 0, run.out
    assert run.passed() == ["tests/cli/test_s.py::test_serial"], run.out
    # A path or node ID named on the command line that runs nothing still exits 5: the rule is
    # for a whole-tree pass only (U2B-F1).
    for args in (("-n", "0"), ("-n", "2")):
        named = run_pytest(root, "-q", "--serial", *args, "tests/config/test_c.py::test_plain")
        assert named.code == 5, (args, named.out)
    empty = plant(tmp_path / "empty", {"tests/config/test_none.py": "X = 1\n"})
    assert run_pytest(empty, "-q", "--serial").code == 5
    # The RDM-102 skip guard still wins: a harness directory skipped at collection fails a
    # pass that has nothing else to run.
    skipped = plant(
        tmp_path / "skipped",
        {
            "tests/config/test_c.py": PLAIN,
            "tests/cli/conftest.py": CONFTEST_SKIP,
            "tests/cli/test_s.py": SERIAL,
        },
    )
    run = run_pytest(skipped, "-q", "-rA", "--serial")
    assert run.code == 1, run.out
    assert f"{GUARD}tests/cli (planted conftest skip)" in run.out, run.out


IN_PROCESS = """
    import os

    import pytest


    def test_plain_where(worker_id):
        assert worker_id == "master"
        assert "PYTEST_XDIST_WORKER" not in os.environ


    @pytest.mark.serial
    def test_serial_where(worker_id):
        assert worker_id == "master"
        assert "PYTEST_XDIST_WORKER" not in os.environ
    """


@pytest.mark.slow
def test_serial_runs_in_process__RDM_223(tmp_path: Path) -> None:
    root = plant(tmp_path, {"tests/cli/test_where.py": IN_PROCESS})
    alone = run_pytest(root, "-q", "-rA", "--serial")  # addopts holds `-n auto`
    assert alone.code == 0, alone.out
    assert alone.passed() == ["tests/cli/test_where.py::test_serial_where"], alone.out
    debug = run_pytest(root, "-q", "-rA", "-n", "0")
    assert debug.code == 0, debug.out
    assert debug.passed() == ["tests/cli/test_where.py::test_plain_where"], debug.out
    # Control: the same check fails on a worker, so the passes above mean "in process".
    spread = run_pytest(root, "-q", "-rA", "-n", "2")
    assert spread.code == 1, spread.out


def _fake_cores(monkeypatch: pytest.MonkeyPatch, logical: int, physical: int) -> None:
    import psutil

    monkeypatch.setattr(
        psutil, "cpu_count", lambda logical=True, lo=logical, ph=physical: lo if logical else ph
    )
    monkeypatch.setattr(os, "cpu_count", lambda lo=logical: lo)


@pytest.mark.slow
def test_worker_count_is_capped__RDM_223(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """`-n auto` gives one worker per logical core, at most 8 (U2-F6): a 4-vCPU runner with 2
    physical cores gets 4. `-n logical` and `PYTEST_XDIST_AUTO_NUM_WORKERS` are honoured, `0`
    included (U2-F10)."""
    from types import SimpleNamespace

    from tests import conftest

    auto = SimpleNamespace(option=SimpleNamespace(numprocesses="auto"))
    logical = SimpleNamespace(option=SimpleNamespace(numprocesses="logical"))
    monkeypatch.delenv("PYTEST_XDIST_AUTO_NUM_WORKERS", raising=False)
    for cores, want in ((2, 2), (4, 4), (8, 8), (16, 8)):
        _fake_cores(monkeypatch, logical=cores, physical=max(cores // 2, 1))
        assert conftest.pytest_xdist_auto_num_workers(config=auto) == want, cores
        assert conftest.pytest_xdist_auto_num_workers(config=None) == want, cores
        assert conftest.pytest_xdist_auto_num_workers(config=logical) == cores, cores
    for chosen in ("3", "0"):
        monkeypatch.setenv("PYTEST_XDIST_AUTO_NUM_WORKERS", chosen)
        assert conftest.pytest_xdist_auto_num_workers(config=auto) == int(chosen)
        assert conftest.pytest_xdist_auto_num_workers(config=logical) == int(chosen)

    # The hook is the one xdist calls for `-n auto` (from addopts) and `-n logical`.
    (tmp_path / "fakecores.py").write_text(
        "import os\nimport psutil\n\n"
        "psutil.cpu_count = lambda logical=True: 9 if logical else 3\n"
        "os.cpu_count = lambda: 9\n",
        encoding="utf-8",
    )
    (tmp_path / "fourvcpu.py").write_text(
        "import os\nimport psutil\n\n"
        "psutil.cpu_count = lambda logical=True: 4 if logical else 2\n"
        "os.cpu_count = lambda: 4\n",
        encoding="utf-8",
    )
    root = plant(tmp_path / "p", {"tests/cli/test_where.py": IN_PROCESS})
    env = {"PYTHONPATH": str(tmp_path)}
    for plugin, args, workers in (
        ("fakecores", (), "8 workers"),
        ("fourvcpu", (), "4 workers"),
        ("fakecores", ("-n", "logical"), "9 workers"),
    ):
        run = run_pytest(root, "-p", plugin, *args, env=env)
        assert run.code == 1, run.out  # `test_plain_where` fails on a worker
        assert workers in run.out, (plugin, args, run.out)
    chosen = run_pytest(root, "-p", "fakecores", env={**env, "PYTEST_XDIST_AUTO_NUM_WORKERS": "3"})
    assert chosen.code == 1, chosen.out
    assert "3 workers" in chosen.out, chosen.out
    alone = run_pytest(
        root, "-q", "-rA", "-p", "fakecores", env={**env, "PYTEST_XDIST_AUTO_NUM_WORKERS": "0"}
    )
    assert alone.code == 0, alone.out  # in process: `worker_id == "master"`
    assert alone.passed() == ["tests/cli/test_where.py::test_plain_where"], alone.out


# --- RDM-102: no skip under the harness paths -----------------------------------------------

HARNESS_PATHS = ("tests/cli", "tests/api/conformance", "tests/support")
GUARD = "RDM-102 skip under a harness path: "

SKIPS = """
    import pytest


    @pytest.fixture
    def skipping():
        pytest.skip("planted fixture skip")


    @pytest.mark.skip(reason="planted marker skip")
    def test_marker():
        pass


    @pytest.mark.skipif(True, reason="planted skipif")
    def test_skipif():
        pass


    def test_body():
        pytest.skip("planted body skip")


    def test_fixture(skipping):
        pass


    def test_passes():
        pass


    @pytest.mark.serial
    @pytest.mark.skip(reason="planted marker skip")
    def test_marker_serial():
        pass


    @pytest.mark.serial
    def test_body_serial():
        pytest.skip("planted body skip")


    @pytest.mark.serial
    def test_fixture_serial(skipping):
        pass


    @pytest.mark.serial
    def test_passes_serial():
        pass
    """

IMPORT_SKIP = 'import pytest\n\npytest.importorskip("retrellys_planted_missing_module")\n\n\n' + (
    "def test_never():\n    pass\n"
)


CONFTEST_SKIP = 'import pytest\n\npytest.skip("planted conftest skip", allow_module_level=True)\n'
CONFTEST_IMPORT_SKIP = 'import pytest\n\npytest.importorskip("retrellys_planted_missing_module")\n'


@pytest.mark.slow
def test_skip_guard_fails_on_each_kind_of_skip__RDM_102(tmp_path: Path) -> None:
    files = {"tests/storage/test_store_skip.py": SKIPS}  # not a harness path: no failure
    for path in HARNESS_PATHS:
        stem = path.replace("/", "_")
        files[f"{path}/test_{stem}_skips.py"] = SKIPS
        files[f"{path}/test_{stem}_import.py"] = IMPORT_SKIP
    root = plant(tmp_path, files)

    def named(run: Run) -> set[str]:
        return {line.split(" (")[0] for line in run.lines_with(GUARD)}

    for mode, suffix in ((("-n", "2"), ""), (("--serial",), "_serial")):
        run = run_pytest(root, "-q", "-rA", *mode)
        assert run.code == 1, run.out
        want = set()
        for path in HARNESS_PATHS:
            stem = path.replace("/", "_")
            module = f"{path}/test_{stem}_skips.py"
            kinds = (
                ("marker", "skipif", "body", "fixture")
                if not suffix
                else (
                    "marker",
                    "body",
                    "fixture",
                )
            )
            want |= {f"{module}::test_{kind}{suffix}" for kind in kinds}
            want.add(f"{path}/test_{stem}_import.py")  # a skip at collection (importorskip)
        assert named(run) == want, (mode, run.out)
        assert f"test_passes{suffix}" in " ".join(run.passed()), run.out

    # A conftest under a harness path that skips at import skips its whole directory; the
    # report's node ID is the directory. In process and on workers alike (U2-F5).
    files = {
        "tests/cli/conftest.py": CONFTEST_SKIP,
        "tests/api/conformance/conftest.py": CONFTEST_IMPORT_SKIP,
        "tests/support/conftest.py": CONFTEST_SKIP,
        "tests/docs/test_runs.py": SERIAL + "\n\n" + PLAIN,
    }
    for path in HARNESS_PATHS:
        files[f"{path}/test_{path.replace('/', '_')}_x.py"] = SERIAL + "\n\n" + PLAIN
    root = plant(tmp_path / "conftest_skips", files)
    for mode in (("-n", "0"), ("-n", "2"), ("--serial",)):
        run = run_pytest(root, "-q", "-rA", *mode)
        assert run.code == 1, (mode, run.out)
        assert named(run) == set(HARNESS_PATHS), (mode, run.out)
        assert len(run.passed()) == 1, (mode, run.out)  # tests/docs still runs


# --- RDM-224 (3): JUnit properties ----------------------------------------------------------


@pytest.mark.slow
def test_junit_properties_carry_suite_and_markers__RDM_224(tmp_path: Path) -> None:
    root = plant(
        tmp_path,
        {
            "tests/storage/test_props.py": """
                import pytest


                @pytest.mark.process
                @pytest.mark.slow
                def test_process_slow():
                    pass


                def test_core():
                    pass
                """,
            "tests/docs/test_docprops.py": PLAIN,
        },
    )
    xml = tmp_path / "junit.xml"
    run = run_pytest(root, "-q", "-n", "2", f"--junitxml={xml}")
    assert run.code == 0, run.out
    props: dict[str, dict[str, str]] = {}
    for case in ET.parse(xml).getroot().iter("testcase"):
        values = {p.get("name"): p.get("value") for p in case.iter("property")}
        props[case.get("name")] = values
    assert props["test_process_slow"]["suite"] == "storage-process"
    assert set(props["test_process_slow"]["markers"].split(",")) >= {"process", "slow"}
    assert props["test_core"]["suite"] == "storage-core"
    assert props["test_core"]["markers"] == ""
    assert props["test_plain"]["suite"] == "docs"


# --- Process-marker guard (error boundaries: process helpers) -------------------------------

PROCESS_GUARD = """
    import subprocess
    import sys
    import threading

    import pytest


    def _child():
        subprocess.run([sys.executable, "-c", "pass"], check=True, timeout=60)


    def test_child_unmarked():
        _child()


    @pytest.mark.process
    def test_child_marked():
        _child()


    def test_child_from_a_thread_unmarked():
        def swallow():
            try:
                _child()
            except BaseException:
                pass

        t = threading.Thread(target=swallow)
        t.start()
        t.join()


    def _heartbeat():
        t = threading.Thread(target=lambda: None, name="lease-heartbeat-planted")
        t.start()
        t.join()


    def test_heartbeat_unmarked():
        _heartbeat()


    @pytest.mark.process
    def test_heartbeat_marked():
        _heartbeat()


    def test_worker_loop_unmarked():
        from retrellysrag.storage import worker

        worker._Runner.run(None)


    def test_plain_thread_unmarked():
        t = threading.Thread(target=lambda: None, name="other")
        t.start()
        t.join()
    """


# The guard must see the real lease heartbeat, not a thread name the test chose (U2-F3), and
# a `multiprocessing` start with every start method of this system (U2-F4).
PROCESS_GUARD_REAL = """
    import concurrent.futures
    import multiprocessing
    import os

    import pytest

    from retrellysrag.storage.lease import WorkerLease
    from tests.support import timing
    from tests.support.store_fixtures import make_registry


    def _hold_a_lease(data_home):
        registry, cfg = make_registry(data_home, **timing.worker_overrides())
        uid = registry.create_corpus("alpha").corpus_uid
        lease = WorkerLease(registry, cfg, holder_kind="server")
        result = lease.try_acquire(uid)
        try:
            assert result.state == "acquired", result
        finally:
            if result.token is not None:
                lease.release(result.token)


    def test_real_lease_unmarked(data_home):
        _hold_a_lease(data_home)


    @pytest.mark.process
    def test_real_lease_marked(data_home):
        _hold_a_lease(data_home)


    @pytest.mark.parametrize("method", multiprocessing.get_all_start_methods())
    def test_mp_unmarked(method):
        child = multiprocessing.get_context(method).Process(target=os.getpid)
        child.start()
        child.join(60)
        assert child.exitcode == 0


    def test_pool_unmarked():
        spawn = multiprocessing.get_context("spawn")
        with concurrent.futures.ProcessPoolExecutor(1, mp_context=spawn) as pool:
            assert pool.submit(os.getpid).result(timeout=60) > 0
    """


@pytest.mark.slow  # starts child pytest runs: 1.0 to 1.8 s alone, 2.65 s under load
def test_process_helpers_need_the_process_marker__RDM_222(tmp_path: Path) -> None:
    import multiprocessing

    root = plant(
        tmp_path,
        {
            **support_files(),
            "tests/storage/test_pg_real.py": PROCESS_GUARD_REAL,
            "tests/storage/test_pg.py": PROCESS_GUARD,
            "tests/cli/test_cli_child.py": (
                "import subprocess\nimport sys\n\n\ndef test_child_outside_storage():\n"
                "    subprocess.run([sys.executable, '-c', 'pass'], check=True, timeout=60)\n"
            ),
        },
    )
    for mode in (("-n", "0"), ("-n", "2")):
        run = run_pytest(root, "-q", "-rA", *mode)
        assert run.code == 1, run.out
        failed = {line.split(" - ")[0] for line in run.lines_with("FAILED ")}
        module = "tests/storage/test_pg.py"
        real = "tests/storage/test_pg_real.py"
        mp = {f"{real}::test_mp_unmarked[{m}]" for m in multiprocessing.get_all_start_methods()}
        assert failed == {
            f"{module}::test_child_unmarked",
            f"{module}::test_child_from_a_thread_unmarked",
            f"{module}::test_heartbeat_unmarked",
            f"{module}::test_worker_loop_unmarked",
            f"{real}::test_real_lease_unmarked",
            f"{real}::test_pool_unmarked",
            *mp,
        }, run.out
        assert set(run.passed()) == {
            f"{module}::test_child_marked",
            f"{module}::test_heartbeat_marked",
            f"{module}::test_plain_thread_unmarked",
            f"{real}::test_real_lease_marked",
            "tests/cli/test_cli_child.py::test_child_outside_storage",
        }, run.out
        for name in ("test_child_unmarked", "test_heartbeat_unmarked", "test_worker_loop_unmarked"):
            assert f"{module}::{name} starts" in run.out, run.out
        assert f"{real}::test_real_lease_unmarked starts a lease heartbeat" in run.out, run.out
        for nodeid in (*mp, f"{real}::test_pool_unmarked"):
            assert f"{nodeid} starts a process" in run.out, (nodeid, run.out)
        assert "without the `process` marker" in run.out, run.out
