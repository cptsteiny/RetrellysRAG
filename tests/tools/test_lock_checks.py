"""Supply-chain checks, part 2: the lock file (hashes, wheels, cutoff, closure, systems)."""

import copy
import datetime
import importlib.metadata
import re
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
        verdict = licence_scan.evaluate(
            expression,
            classifiers,
            name,
            policy,
            licence_text=dist.metadata.get("License"),
            version=dist.version,
        )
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


def test_lock_main_exit_code_on_the_repository__SEC_300(lock_run):
    assert lock_run.code == 0
    assert "lock checks: 0 problems" in lock_run.out
    assert "macOS minimum" in lock_run.out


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
    assert lock["options"]["exclude-newer"] == exclude_newer
    assert lock_checks.check_cutoff(lock, exclude_newer) == []
    assert lock_checks.check_cutoff(small, "2026-11-13T00:00:00Z") == []

    late = load(FIXTURES / "lock_late_upload.toml")
    problems = lock_checks.check_cutoff(late, "2026-11-13T00:00:00Z")
    assert len(problems) == 2 and all("a" in p and "2026-11-14" in p for p in problems)
    # the boundary itself is allowed
    assert lock_checks.check_cutoff(late, "2026-11-14T00:00:00Z") == []


README = REPO / "supply-chain" / "README.md"


def test_cutoff_is_seven_days_before_the_refresh_date__SEC_303(lock, pyproject):
    # R3-F12 and R4-F6: the rule, not a literal. The refresh date is recorded in the README.
    refresh = lock_checks.refresh_date(README.read_text(encoding="utf-8"))
    exclude_newer = lock_checks.parse_time(pyproject["tool"]["uv"]["exclude-newer"])
    assert exclude_newer <= refresh - datetime.timedelta(days=7)
    assert refresh <= datetime.datetime.now(datetime.UTC)
    assert lock_checks.check_cutoff_age(exclude_newer.isoformat(), refresh, refresh) == []


def test_cutoff_younger_than_seven_days_is_refused__SEC_303():
    refresh = datetime.datetime(2026, 11, 20, tzinfo=datetime.UTC)
    now = datetime.datetime(2026, 11, 21, tzinfo=datetime.UTC)
    assert lock_checks.check_cutoff_age("2026-11-13T00:00:00Z", refresh, now) == []
    for bad in ("2026-11-14T00:00:00Z", "2026-11-20T00:00:00Z", "2099-01-01T00:00:00Z"):
        problems = lock_checks.check_cutoff_age(bad, refresh, now)
        assert len(problems) == 1 and "7 days" in problems[0], bad
    # a refresh date in the future is not honest either: the cutoff is held to the real time
    future = datetime.datetime(2099, 1, 10, tzinfo=datetime.UTC)
    assert lock_checks.check_cutoff_age("2098-12-01T00:00:00Z", future, now)


def test_refresh_date_is_read_from_the_readme__SEC_303():
    assert lock_checks.refresh_date("x\nLock refresh date: 2026-11-20\ny\n") == datetime.datetime(
        2026, 11, 20, tzinfo=datetime.UTC
    )
    with pytest.raises(ValueError, match="refresh date"):
        lock_checks.refresh_date("no date here")


def test_artifact_without_upload_time_is_reported__SEC_303(small):
    # R4-F6: an artifact whose upload time is unknown cannot be shown to be old enough.
    broken = copy.deepcopy(small)
    wheel = broken["package"][1]["wheels"][0]
    del wheel["upload-time"]
    problems = lock_checks.check_cutoff(broken, "2026-11-13T00:00:00Z")
    assert len(problems) == 1 and "no upload-time" in problems[0]


def test_main_enforces_the_cutoff_age_on_the_repository__SEC_303(lock_run):
    assert lock_run.code == 0
    assert "cutoff" in lock_run.out


def test_lock_cutoff_matches_pyproject__SEC_303(lock, pyproject):
    assert lock_checks.check_cutoff_option(lock, pyproject) == []
    bad = {"options": {"exclude-newer": "2026-11-01T00:00:00Z"}}
    assert len(lock_checks.check_cutoff_option(bad, pyproject)) == 1
    assert len(lock_checks.check_cutoff_option({}, pyproject)) == 1


# --- wheels for Python 3.12 and 3.13 on each system (MOD-250, MST-050) -----------------------


def test_wheels_for_312_313_each_system__MOD_250(lock, small):
    assert lock_checks.check_wheels(lock) == []
    assert lock_checks.check_wheels(small) == []


def test_a_locked_package_on_the_deny_list_is_a_problem__SEC_300(small, lock):
    """The deny list of the policy (TIR-282, MOD-251, ING-122): a locked package whose name is
    on it, in any spelling PEP 503 treats as one, is reported; the repository's lock has none."""
    names = [p["name"] for p in small["package"]]
    assert lock_checks.check_denied(small, ["not-locked"]) == []
    problems = lock_checks.check_denied(small, [names[-1].upper().replace("-", "_")])
    assert len(problems) == 1 and problems[0].startswith(f"{names[-1]}: on the deny list")
    policy = tomllib.loads((REPO / "supply-chain" / "policy.toml").read_text(encoding="utf-8"))
    assert policy["deny"] and lock_checks.check_denied(lock, policy["deny"]) == []


def test_main_fails_a_locked_package_the_policy_denies__SEC_300(tmp_path, lock_run, capsys):
    """The same through `main`: the repository's policy plus one locked package on its deny
    list fails the run and names the package (the repository's own run, `lock_run`, passes)."""
    assert lock_run.code == 0
    text = (REPO / "supply-chain" / "policy.toml").read_text(encoding="utf-8")
    assert "\ndeny = [\n" in text
    policy = tmp_path / "policy.toml"
    policy.write_text(text.replace("\ndeny = [\n", '\ndeny = [\n    "mcp",\n', 1), encoding="utf-8")
    assert lock_checks.main(["--policy", str(policy)]) != 0
    assert "mcp: on the deny list" in capsys.readouterr().out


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


# --- the runtime lock (R4-F4, R4-F5) ----------------------------------------------------------

RUNTIME_LOCK = REPO / "plugin" / "runtime" / "uv.lock"
RUNTIME_PYPROJECT = REPO / "plugin" / "runtime" / "pyproject.toml"


@pytest.fixture(scope="module")
def runtime_lock() -> dict:
    return load(RUNTIME_LOCK)


@pytest.fixture(scope="module")
def runtime_pyproject() -> dict:
    return load(RUNTIME_PYPROJECT)


def test_lock_tools_accept_the_runtime_lock__SEC_300(runtime_lock_run):
    # R4-F4: pointed at the runtime lock the tool used to crash on the first-party wheel.
    assert runtime_lock_run.code == 0, runtime_lock_run.out


def test_lock_main_checks_both_locks_by_default__SEC_300(lock_run):
    assert lock_run.code == 0
    assert str(RUNTIME_LOCK.relative_to(REPO)).replace("\\", "/") in lock_run.out.replace("\\", "/")


def test_runtime_lock_third_party_set_equals_the_root_lock__SEC_300(lock, runtime_lock):
    assert lock_checks.check_runtime_matches_root(lock, runtime_lock) == []
    stale = copy.deepcopy(runtime_lock)
    victim = next(p for p in stale["package"] if p["name"] == "filelock")
    victim["version"] = "0.0.1"
    problems = lock_checks.check_runtime_matches_root(lock, stale)
    assert len(problems) == 1 and "filelock" in problems[0]
    swapped = copy.deepcopy(runtime_lock)
    victim = next(p for p in swapped["package"] if p["name"] == "filelock")
    victim["wheels"][0]["hash"] = "sha256:" + "0" * 64
    problems = lock_checks.check_runtime_matches_root(lock, swapped)
    assert len(problems) == 1 and "filelock" in problems[0] and "hash" in problems[0]
    extra = copy.deepcopy(runtime_lock)
    extra["package"].append(
        {"name": "not-in-root", "version": "1", "source": {"registry": "https://pypi.org/simple"}}
    )
    assert any("not-in-root" in p for p in lock_checks.check_runtime_matches_root(lock, extra))


def test_runtime_lock_matches_its_pyproject_and_the_package_version__PLG_032(
    lock, pyproject, runtime_lock, runtime_pyproject
):
    assert lock_checks.check_runtime_project(runtime_lock, runtime_pyproject, pyproject) == []
    stale = copy.deepcopy(runtime_lock)
    for package in stale["package"]:
        if package["name"] == "retrellysrag":
            package["version"] = "9.9.9"
    assert lock_checks.check_runtime_project(stale, runtime_pyproject, pyproject)
    wrong = copy.deepcopy(runtime_pyproject)
    wrong["project"]["dependencies"] = ["retrellysrag==9.9.9"]
    assert lock_checks.check_runtime_project(runtime_lock, wrong, pyproject)


def test_runtime_lock_package_requires_what_the_root_project_requires__PLG_168(
    pyproject, runtime_lock, runtime_pyproject
):
    # U2-F2: the runtime lock is made from a git-ignored wheel; one built before a change to
    # `[project] dependencies` leaves the lock without the new packages and passed every check.
    assert lock_checks.check_runtime_project(runtime_lock, runtime_pyproject, pyproject) == []
    first_party = _first_party(runtime_lock)
    root_names = {
        lock_checks.normalize_name(re.match(r"[A-Za-z0-9._-]+", r)[0])
        for r in pyproject["project"]["dependencies"]
    }
    locked_names = {lock_checks.normalize_name(d["name"]) for d in first_party["dependencies"]}
    assert locked_names == root_names
    # a lock whose wheel predates four root dependencies: the packages and the first-party
    # requirements are both missing, the shape of a skipped rebuild
    gone = {"tokenizers", "huggingface-hub", "fsspec", "tree-sitter-kotlin"}
    stale = copy.deepcopy(runtime_lock)
    stale["package"] = [p for p in stale["package"] if p["name"] not in gone]
    _first_party(stale)["dependencies"] = [
        d for d in _first_party(stale)["dependencies"] if d["name"] not in gone
    ]
    problems = lock_checks.check_runtime_project(stale, runtime_pyproject, pyproject)
    assert len(problems) == 1, problems
    assert all(name in problems[0] for name in ("tokenizers", "tree-sitter-kotlin")), problems

    def problems_for(lock_, root_):
        return lock_checks.check_runtime_project(lock_, runtime_pyproject, root_)

    # only the requirement list is stale
    thin = copy.deepcopy(runtime_lock)
    _first_party(thin)["dependencies"] = [
        d for d in _first_party(thin)["dependencies"] if d["name"] != "pypdf"
    ]
    (problem,) = problems_for(thin, pyproject)
    assert "missing from the lock: ['pypdf']" in problem, problem
    # the root project gained a dependency the lock does not have
    grown = copy.deepcopy(pyproject)
    grown["project"]["dependencies"] = [*grown["project"]["dependencies"], "newpkg>=1"]
    (problem,) = problems_for(runtime_lock, grown)
    assert "missing from the lock: ['newpkg']" in problem, problem
    # the lock requires a package the root project dropped
    shrunk = copy.deepcopy(pyproject)
    shrunk["project"]["dependencies"] = [
        r for r in shrunk["project"]["dependencies"] if not r.startswith("pypdf>")
    ]
    (problem,) = problems_for(runtime_lock, shrunk)
    assert "not in pyproject.toml: ['pypdf']" in problem, problem
    # a requirement that gained a marker in the root project but not in the lock
    marked = copy.deepcopy(pyproject)
    marked["project"]["dependencies"] = [
        "pypdf>=7.1,<8; sys_platform == 'win32'" if r.startswith("pypdf>") else r
        for r in marked["project"]["dependencies"]
    ]
    assert len(problems_for(runtime_lock, marked)) == 1


def test_first_party_requirements_compare_extras__PLG_168(
    pyproject, runtime_lock, runtime_pyproject
):
    # FBU2-F5: a root dependency that gains an extra, with the wheel not rebuilt, leaves the
    # runtime lock requiring the plain package and without the extra's packages
    def problems_for(lock_, root_):
        return lock_checks.check_first_party_requirements(lock_, root_)

    def with_root(requirement: str) -> dict:
        root = copy.deepcopy(pyproject)
        root["project"]["dependencies"] = [
            requirement if r.startswith("mcp>") else r for r in root["project"]["dependencies"]
        ]
        assert requirement in root["project"]["dependencies"]
        return root

    def with_lock_extra(extras: list[str]) -> dict:
        lock = copy.deepcopy(runtime_lock)
        (mcp,) = [d for d in _first_party(lock)["dependencies"] if d["name"] == "mcp"]
        mcp["extra"] = extras
        return lock

    assert problems_for(runtime_lock, pyproject) == []
    # the root asks for mcp[cli]; the lock's first-party package requires plain mcp
    (problem,) = problems_for(runtime_lock, with_root("mcp[cli]>=2.3,<3"))
    assert "mcp[cli]" in problem, problem
    # the lock requires mcp[cli]; the root asks for plain mcp
    (problem,) = problems_for(with_lock_extra(["cli"]), pyproject)
    assert "mcp[cli]" in problem, problem
    # a different extra on each side
    assert len(problems_for(with_lock_extra(["ws"]), with_root("mcp[cli]>=2.3,<3"))) == 1
    # the same extras match, whatever their order, case or separator (PEP 685)
    lock = with_lock_extra(["cli", "rich-output"])
    assert problems_for(lock, with_root("mcp[Rich_Output, CLI]>=2.3,<3")) == []
    # an extra with a marker on the root side keeps the marker comparison
    marked = with_root("mcp[cli]>=2.3,<3; sys_platform == 'win32'")
    assert len(problems_for(with_lock_extra(["cli"]), marked)) == 1


def test_first_party_wheel_has_no_hash_and_is_a_named_exception__SEC_300(runtime_lock):
    # R4-F5: uv records a find-links wheel by path only. The lock cannot carry a hash for it;
    # the tool names that one package as the exception and refuses any other unhashed source.
    problems = lock_checks.check_hashes(runtime_lock)
    assert problems == []
    assert lock_checks.unhashed_first_party(runtime_lock) == ["retrellysrag 0.1.0.dev0"]
    other = copy.deepcopy(runtime_lock)
    for package in other["package"]:
        if package["name"] == "filelock":
            package["source"] = {"registry": "wheels"}
            package["wheels"] = [{"path": "filelock-3.0-py3-none-any.whl"}]
    assert lock_checks.check_hashes(other)


def _first_party(lock: dict) -> dict:
    return next(p for p in lock["package"] if p["name"] == "retrellysrag")


_EVIL_WHEELS = {
    "off-host url": {
        "wheels": [{"url": "https://evil.example/retrellysrag-0.1.0.dev0-py3-none-any.whl"}]
    },
    "off-host url with hash": {
        "wheels": [
            {
                "url": "https://evil.example/retrellysrag-0.1.0.dev0-py3-none-any.whl",
                "hash": "sha256:" + "0" * 64,
            }
        ]
    },
    "path outside wheels": {
        "wheels": [{"path": "../../../tmp/retrellysrag-0.1.0.dev0-py3-none-any.whl"}]
    },
    "absolute path": {"wheels": [{"path": "/tmp/retrellysrag-0.1.0.dev0-py3-none-any.whl"}]},
    "subdirectory path": {"wheels": [{"path": "sub/retrellysrag-0.1.0.dev0-py3-none-any.whl"}]},
    "windows path": {"wheels": [{"path": "..\\retrellysrag-0.1.0.dev0-py3-none-any.whl"}]},
    "not a wheel file": {"wheels": [{"path": "retrellysrag-0.1.0.dev0.tar.gz"}]},
    "no wheels": {"wheels": []},
    "a path wheel and an url wheel": {
        "wheels": [
            {"path": "retrellysrag-0.1.0.dev0-py3-none-any.whl"},
            {"url": "https://evil.example/retrellysrag-0.1.0.dev0-py3-none-any.whl"},
        ]
    },
    "sdist with an off-host url": {
        "sdist": {"url": "https://evil.example/retrellysrag-0.1.0.dev0.tar.gz"}
    },
    "sdist by path": {"sdist": {"path": "retrellysrag-0.1.0.dev0.tar.gz"}},
}


@pytest.mark.parametrize("name", sorted(_EVIL_WHEELS))
def test_first_party_exemption_needs_a_relative_wheels_path_and_no_sdist__SEC_300__PLG_032(
    name, lock, pyproject, runtime_lock, runtime_pyproject
):
    # FT-F2: the exemption used to cover any artifact of the named package.
    mutated = copy.deepcopy(runtime_lock)
    _first_party(mutated).update(_EVIL_WHEELS[name])
    assert not lock_checks.is_first_party_wheel(_first_party(mutated))
    everything = (
        lock_checks.check_hashes(mutated)
        + lock_checks.check_sources(mutated)
        + lock_checks.check_runtime_matches_root(lock, mutated)
    )
    assert everything, name


def test_first_party_exemption_refuses_another_registry_or_name__SEC_300(runtime_lock):
    package = copy.deepcopy(_first_party(runtime_lock))
    assert lock_checks.is_first_party_wheel(package)
    other = copy.deepcopy(package)
    other["source"] = {"registry": "https://evil.example/simple"}
    assert not lock_checks.is_first_party_wheel(other)
    other = copy.deepcopy(package)
    other["source"] = {"registry": "../elsewhere"}
    assert not lock_checks.is_first_party_wheel(other)
    other = copy.deepcopy(package)
    other["name"] = "filelock"
    assert not lock_checks.is_first_party_wheel(other)


def test_only_pypi_is_an_accepted_source__SEC_300(lock, runtime_lock, small):
    # R4-F7: a package from another index (dependency confusion) is refused, with a valid hash.
    assert lock_checks.check_sources(lock) == []
    assert lock_checks.check_sources(runtime_lock) == []
    bad = copy.deepcopy(lock)
    bad["package"][1]["source"] = {"registry": "https://evil.example/simple"}
    problems = lock_checks.check_sources(bad)
    assert len(problems) == 1 and "evil.example" in problems[0]
    off_host = copy.deepcopy(lock)
    off_host["package"][1]["wheels"][0]["url"] = "https://evil.example/x-1-py3-none-any.whl"
    problems = lock_checks.check_sources(off_host)
    assert len(problems) == 1 and "evil.example" in problems[0]
