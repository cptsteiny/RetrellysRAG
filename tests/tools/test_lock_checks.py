"""Supply-chain checks, part 2: the lock file (hashes, wheels, cutoff, closure, systems)."""

import copy
import importlib.metadata
import sys
import tomllib
from pathlib import Path

import pytest

REPO = Path(__file__).resolve().parents[2]
SC_DIR = REPO / "tools" / "supply_chain"
FIXTURES = Path(__file__).resolve().parent / "fixtures"

if str(SC_DIR) not in sys.path:
    sys.path.insert(0, str(SC_DIR))

import licence_scan  # noqa: E402
import lock_checks  # noqa: E402


def load(path: Path) -> dict:
    return tomllib.loads(path.read_text(encoding="utf-8"))


@pytest.fixture(scope="module")
def lock() -> dict:
    return load(REPO / "uv.lock")


@pytest.fixture(scope="module")
def pyproject() -> dict:
    return load(REPO / "pyproject.toml")


@pytest.fixture(scope="module")
def small() -> dict:
    return load(FIXTURES / "lock_small.toml")


def names(lock: dict) -> set[str]:
    return {p["name"] for p in lock["package"]}


# --- closure ---------------------------------------------------------------------------------


def test_runtime_closure_follows_edges_and_extras_not_dev__MOD_253(small):
    closure = lock_checks.runtime_closure(small)
    # a, b, f from the project; c and e through a (markers ignored: every system); g through
    # the extra "crypto" of f; d is dev only; h is unreachable
    assert closure == {"a", "b", "c", "e", "f", "g"}


def test_runtime_closure_on_the_real_lock__MOD_253(lock):
    closure = lock_checks.runtime_closure(lock)
    assert {"mcp", "filelock", "psutil", "tomlkit", "pydantic", "starlette"} <= closure
    assert {"pytest", "ruff", "pytest-timeout", "pywinpty", "retrellysrag"}.isdisjoint(closure)
    assert "pyjwt" in closure and "cryptography" in closure  # mcp needs pyjwt[crypto]


def test_runtime_closure_permissive__MOD_253(lock):
    policy = licence_scan.load_policy()
    closure = lock_checks.runtime_closure(lock)
    checked = 0
    for name in sorted(closure):
        try:
            dist = importlib.metadata.distribution(name)
        except importlib.metadata.PackageNotFoundError:
            continue  # a package for another system (pywin32) is scanned where it installs
        expression, classifiers = licence_scan.read_licence(
            dist.metadata, dist.metadata.get_all("Classifier") or []
        )
        verdict = licence_scan.evaluate(expression, classifiers, name, policy)
        assert verdict.ok, (name, verdict.reason)
        checked += 1
    assert checked >= 20


# --- hashes and wheels only (SEC-300) --------------------------------------------------------


def test_lock_hashes_and_wheels_only__SEC_300(lock, pyproject, small):
    assert lock_checks.check_hashes(lock) == []
    assert lock_checks.check_has_wheels(lock) == []
    assert lock_checks.check_no_build(pyproject) == []
    # every non-project package carries artifacts, and the project itself is skipped
    assert len(lock["package"]) > 20

    assert lock_checks.check_hashes(small) == []
    assert lock_checks.check_has_wheels(small) == []

    sdist_only = load(FIXTURES / "lock_sdist_only.toml")
    problems = lock_checks.check_has_wheels(sdist_only)
    assert len(problems) == 1 and "a" in problems[0] and "no wheel" in problems[0]

    no_hash = load(FIXTURES / "lock_no_hash.toml")
    problems = lock_checks.check_hashes(no_hash)
    assert problems and all("a" in p and "hash" in p for p in problems)

    builds_allowed = load(FIXTURES / "pyproject_builds_allowed.toml")
    problems = lock_checks.check_no_build(builds_allowed)
    assert len(problems) == 1 and "no-build" in problems[0]


def test_lock_main_exit_code_on_the_repository__SEC_300(capsys):
    assert lock_checks.main([]) == 0
    out = capsys.readouterr().out
    assert "lock checks: 0 problems" in out
    assert "macOS minimum" in out


def test_lock_main_fails_on_a_bad_lock__SEC_300(capsys):
    argv = [
        "--lock", str(FIXTURES / "lock_sdist_only.toml"),
        "--pyproject", str(FIXTURES / "pyproject_builds_allowed.toml"),
    ]  # fmt: skip
    assert lock_checks.main(argv) == 1
    out = capsys.readouterr().out
    assert "no wheel" in out and "no-build" in out


# --- seven-day cutoff (SEC-303) --------------------------------------------------------------


def test_lock_respects_seven_day_cutoff__SEC_303(lock, pyproject, small):
    exclude_newer = pyproject["tool"]["uv"]["exclude-newer"]
    assert exclude_newer == "2026-11-13T00:00:00Z"
    assert lock["options"]["exclude-newer"] == exclude_newer
    assert lock_checks.check_cutoff(lock, exclude_newer) == []
    assert lock_checks.check_cutoff(small, "2026-11-13T00:00:00Z") == []

    late = load(FIXTURES / "lock_late_upload.toml")
    problems = lock_checks.check_cutoff(late, "2026-11-13T00:00:00Z")
    assert len(problems) == 2 and all("a" in p and "2026-11-14" in p for p in problems)
    # the boundary itself is allowed
    assert lock_checks.check_cutoff(late, "2026-11-14T00:00:00Z") == []


def test_lock_cutoff_matches_pyproject__SEC_303(lock, pyproject):
    assert lock_checks.check_cutoff_option(lock, pyproject) == []
    bad = {"options": {"exclude-newer": "2026-11-01T00:00:00Z"}}
    assert len(lock_checks.check_cutoff_option(bad, pyproject)) == 1
    assert len(lock_checks.check_cutoff_option({}, pyproject)) == 1


def test_refresh_procedure_is_documented__SEC_303():
    readme = (REPO / "supply-chain" / "README.md").read_text(encoding="utf-8")
    assert "refresh date minus 7 days" in readme
    assert "uv lock --upgrade" in readme
    assert "exclude-newer" in readme


# --- wheels for Python 3.12 and 3.13 on each system (MOD-250, MST-050) -----------------------


def test_wheels_for_312_313_each_system__MOD_250(lock, small):
    assert lock_checks.check_wheels(lock) == []
    assert lock_checks.check_wheels(small) == []


def test_check_wheels_reports_a_missing_combination__MOD_250(small):
    # b has no wheel for Windows on cp313 once that file is removed
    broken = copy.deepcopy(small)
    for package in broken["package"]:
        if package["name"] == "b":
            package["wheels"] = [
                w for w in package["wheels"] if "cp313-cp313-win_amd64" not in w["url"]
            ]
    problems = lock_checks.check_wheels(broken)
    assert problems == ["b 2.0: no wheel for cp313 on win_amd64"]


def test_check_wheels_ignores_packages_a_system_does_not_install__MOD_250(small):
    # c has only Windows wheels and is reached only through a marker for win32 ... and e
    # only through the opposite marker, so neither is required elsewhere
    assert lock_checks.check_wheels(small, systems=("macosx_arm64",)) == []
    # but a package with no marker is required everywhere
    broken = copy.deepcopy(small)
    for package in broken["package"]:
        if package["name"] == "a":
            package["wheels"] = [{"url": "https://x/a-1.0-cp312-cp312-win_amd64.whl", "hash": "x"}]
    problems = lock_checks.check_wheels(broken)
    assert any(p.startswith("a 1.0: no wheel for cp313 on win_amd64") for p in problems)
    assert any(p.startswith("a 1.0: no wheel for cp312 on macosx_arm64") for p in problems)


def test_marker_evaluation__MOD_250():
    ev = lock_checks.evaluate_marker
    win = {
        "sys_platform": "win32",
        "implementation_name": "cpython",
        "python_full_version": "3.13.0",
    }
    mac = {
        "sys_platform": "darwin",
        "implementation_name": "cpython",
        "python_full_version": "3.12.4",
    }
    assert ev("sys_platform == 'win32'", win) and not ev("sys_platform == 'win32'", mac)
    assert ev("sys_platform != 'emscripten'", win)
    assert ev("implementation_name != 'PyPy'", mac)
    assert ev("python_full_version < '3.13'", mac) and not ev("python_full_version < '3.13'", win)
    assert ev("sys_platform == 'win32' or python_full_version < '3.13'", mac)
    assert not ev("sys_platform == 'win32' and python_full_version < '3.13'", mac)
    assert ev("(sys_platform == 'darwin') and python_full_version >= '3.12'", mac)
    assert ev(None, mac) and ev("", mac)
    assert ev("unknown_variable == 'x'", mac)  # unknown means required: the safe side


@pytest.mark.parametrize(
    ("filename", "python", "system", "expected"),
    [
        ("p-1-py3-none-any.whl", "cp312", "win_amd64", True),
        ("p-1-py2.py3-none-any.whl", "cp313", "macosx_arm64", True),
        ("p-1-cp312-cp312-win_amd64.whl", "cp312", "win_amd64", True),
        ("p-1-cp312-cp312-win_amd64.whl", "cp313", "win_amd64", False),
        ("p-1-cp313-cp313-win32.whl", "cp313", "win_amd64", False),
        ("p-1-cp313-cp313t-win_amd64.whl", "cp313", "win_amd64", False),
        ("p-1-cp37-abi3-win_amd64.whl", "cp313", "win_amd64", True),
        ("p-1-cp314-abi3-win_amd64.whl", "cp313", "win_amd64", False),
        ("p-1-cp313-cp313-macosx_11_0_arm64.whl", "cp313", "macosx_arm64", True),
        ("p-1-cp313-cp313-macosx_10_12_x86_64.whl", "cp313", "macosx_arm64", False),
        ("p-1-cp313-cp313-macosx_10_9_universal2.whl", "cp313", "macosx_arm64", True),
        ("p-1-py3-none-macosx_11_0_arm64.whl", "cp312", "macosx_arm64", True),
        ("p-1-cp312-cp312-manylinux2014_x86_64.manylinux_2_17_x86_64.whl", "cp312",
         "manylinux_x86_64", True),
        ("p-1-cp312-cp312-manylinux_2_28_x86_64.whl", "cp312", "manylinux_x86_64", True),
        ("p-1-cp312-cp312-manylinux2014_aarch64.whl", "cp312", "manylinux_x86_64", False),
        ("p-1-cp312-cp312-musllinux_1_2_x86_64.whl", "cp312", "manylinux_x86_64", False),
        ("p-1-py3-none-linux_armv6l.whl", "cp312", "manylinux_x86_64", False),
        ("p-1-py3-none-manylinux_2_17_x86_64.manylinux2014_x86_64.whl", "cp313",
         "manylinux_x86_64", True),
        ("p-1-1-cp313-cp313-win_amd64.whl", "cp313", "win_amd64", True),  # build tag
    ],
)  # fmt: skip
def test_wheel_compatibility__MOD_250(filename, python, system, expected):
    assert lock_checks.wheel_matches(filename, python, system) is expected


def test_locked_wheels_cover_supported_systems__MST_050(lock, small):
    assert lock_checks.macos_minimum(lock) <= (14, 0)
    assert lock_checks.macos_minimum(small) == (13, 0)  # the abi3 wheel of g; any counts as none
    closure = lock_checks.runtime_closure(lock)
    by_name = {p["name"]: p for p in lock["package"]}
    for name in sorted(closure):
        filenames = [w["url"].rsplit("/", 1)[1] for w in by_name[name].get("wheels", [])]
        if name == "pywin32":  # Windows only: reached through a marker for win32
            assert any("win_amd64" in f for f in filenames)
            continue
        for system in ("win_amd64", "manylinux_x86_64", "macosx_arm64"):
            for python in ("cp312", "cp313"):
                assert any(lock_checks.wheel_matches(f, python, system) for f in filenames), (
                    name,
                    python,
                    system,
                )


def test_macos_minimum_counts_pure_python_as_none__MST_050():
    project = {"name": "p", "version": "1", "source": {"virtual": "."}}
    project["dependencies"] = [{"name": "q"}]
    q = {"name": "q", "version": "1", "source": {"registry": "x"}}
    q["wheels"] = [{"url": "https://x/q-1-py3-none-any.whl"}]
    lock = {"package": [project, q]}
    assert lock_checks.macos_minimum(lock) == (0, 0)
    # the lowest installable wheel counts, not the newest: 11.0 is enough
    lock["package"][1]["wheels"] = [
        {"url": "https://x/q-1-cp312-cp312-macosx_11_0_arm64.whl"},
        {"url": "https://x/q-1-cp312-cp312-macosx_15_0_arm64.whl"},
        {"url": "https://x/q-1-cp313-cp313-macosx_14_0_arm64.whl"},
    ]
    assert lock_checks.macos_minimum(lock) == (14, 0)
    # macOS 10.x universal2 wheels still need 11.0 on Apple Silicon
    lock["package"][1]["wheels"] = [
        {"url": "https://x/q-1-cp312-cp312-macosx_10_9_universal2.whl"},
        {"url": "https://x/q-1-cp313-cp313-macosx_10_13_universal2.whl"},
    ]
    assert lock_checks.macos_minimum(lock) == (11, 0)
