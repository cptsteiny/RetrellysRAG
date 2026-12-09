"""Strict supply-chain checks (owner decision of 2026-11-21; review R4-F10, R4-F11).

* An unscored advisory with a fix above the locked version fails the audit unless a reviewed,
  unexpired ignore entry names it (SEC-304).
* A package the lock names that no CI system installs fails the licence scan unless it is on
  the reviewed `[licence_unscanned]` list (SEC-301).
* A free-text `License` that contradicts the classifiers is `unknown` and fails (SEC-301).
* The first-party wheel exception names PLG-168, the M1 requirement that removes it (SEC-300).

Every fetch is a fake; nothing here touches the network.
"""

import datetime
import json
import re
import sys
import tomllib
from pathlib import Path

import pytest

REPO = Path(__file__).resolve().parents[2]
SC_DIR = REPO / "tools" / "supply_chain"
FIXTURES = Path(__file__).resolve().parent / "fixtures"
POLICY = REPO / "supply-chain" / "policy.toml"
README = REPO / "supply-chain" / "README.md"
RUNTIME_LOCK = REPO / "plugin" / "runtime" / "uv.lock"

if str(SC_DIR) not in sys.path:
    sys.path.insert(0, str(SC_DIR))

import _sc_markers  # noqa: E402
import advisory_audit  # noqa: E402
import licence_scan  # noqa: E402
from _sc_common import PolicyError  # noqa: E402

TODAY = datetime.date(2026, 11, 21)
MIT_CLASSIFIER = "License :: OSI Approved :: MIT License"
GPL_CLASSIFIER = "License :: OSI Approved :: GNU General Public License v3 (GPLv3)"


# --- advisories --------------------------------------------------------------------------------


def _vuln(
    vuln_id: str = "PYSEC-demo-1", *, label=None, vector=None, affected=None, package="demo-pkg"
):
    vuln: dict = {"id": vuln_id, "summary": "demo issue"}
    if label:
        vuln["database_specific"] = {"severity": label}
    if vector:
        vuln["severity"] = [{"type": "CVSS_V4", "score": vector}]
    if affected is None:
        affected = [
            {
                "package": {"ecosystem": "PyPI", "name": package},
                "ranges": [
                    {"type": "ECOSYSTEM", "events": [{"introduced": "0"}, {"fixed": "2.0"}]}
                ],
            }
        ]
    vuln["affected"] = affected
    return vuln


V4_VECTOR = "CVSS:4.0/AV:N/AC:L/AT:N/PR:N/UI:N/VC:H/VI:N/VA:N/SC:N/SI:N/SA:N"


def _fetch(vuln: dict, package: str = "demo-pkg"):
    def fetch(url: str, payload: dict) -> dict:
        if url.endswith("/v1/querybatch"):
            return {
                "results": [
                    {"vulns": [{"id": vuln["id"]}] if q["package"]["name"] == package else []}
                    for q in payload["queries"]
                ]
            }
        return vuln

    return fetch


def _audit(vuln: dict):
    return advisory_audit.audit([("demo-pkg", "1.2.3")], _fetch(vuln))[0]


def _write_lock(path: Path) -> Path:
    path.write_text(
        'version = 1\n[[package]]\nname = "demo-pkg"\nversion = "1.2.3"\n'
        'source = { registry = "https://pypi.org/simple" }\n',
        encoding="utf-8",
    )
    return path


def _write_policy(path: Path, ignores: str = "") -> Path:
    path.write_text(
        'allow = ["MIT"]\ndeny = []\n[mpl_approved]\n[advisory_ignore]\n' + ignores,
        encoding="utf-8",
    )
    return path


def _ignore(
    vuln_id="PYSEC-demo-1", package="demo-pkg", expires="2027-01-31", reviewed="2026-11-21"
) -> str:
    return (
        f'[advisory_ignore."{vuln_id}"]\npackage = "{package}"\n'
        'reason = "only reachable through a code path this project never runs"\n'
        f"reviewed = {reviewed}\nexpires = {expires}\n"
    )


def test_unscored_advisory_with_a_fix_fails__SEC_304():
    for vuln in (_vuln(), _vuln(vector=V4_VECTOR)):  # no score at all; CVSS v4 only
        found = _audit(vuln)
        assert found.severity == "UNKNOWN" and found.fixed == "2.0"
        assert found.blocking is True
        assert found.line().startswith("FAIL") and "unscored" in found.line()


def test_unscored_advisory_without_a_fix_does_not_fail__SEC_304():
    vuln = _vuln(
        affected=[
            {
                "package": {"ecosystem": "PyPI", "name": "demo-pkg"},
                "ranges": [{"type": "ECOSYSTEM", "events": [{"introduced": "0"}]}],
            }
        ]
    )
    found = _audit(vuln)
    assert found.blocking is False and found.fix_unknown is False
    assert found.line().startswith("WARN")


def test_audit_main_fails_on_an_unscored_advisory_without_an_ignore__SEC_304(tmp_path, capsys):
    lock = _write_lock(tmp_path / "uv.lock")
    policy = _write_policy(tmp_path / "policy.toml")
    argv = ["--lock", str(lock), "--policy", str(policy)]
    assert advisory_audit.main(argv, fetch=_fetch(_vuln()), today=TODAY) == 1
    assert "FAIL demo-pkg==1.2.3 PYSEC-demo-1" in capsys.readouterr().out


def test_reviewed_ignore_lets_an_unscored_advisory_pass__SEC_304(tmp_path, capsys):
    lock = _write_lock(tmp_path / "uv.lock")
    policy = _write_policy(tmp_path / "policy.toml", _ignore())
    argv = ["--lock", str(lock), "--policy", str(policy)]
    assert advisory_audit.main(argv, fetch=_fetch(_vuln()), today=TODAY) == 0
    out = capsys.readouterr().out
    assert "IGNORED" in out and "PYSEC-demo-1" in out and "only reachable" in out


def test_expired_ignore_no_longer_applies__SEC_304(tmp_path, capsys):
    lock = _write_lock(tmp_path / "uv.lock")
    expired = _write_policy(
        tmp_path / "p.toml", _ignore(expires="2026-11-20", reviewed="2026-06-01")
    )
    argv = ["--lock", str(lock), "--policy", str(expired)]
    assert advisory_audit.main(argv, fetch=_fetch(_vuln()), today=TODAY) == 1
    out = capsys.readouterr().out
    assert "FAIL" in out and "expired" in out
    # the last day named is still inside the entry
    last_day = _write_policy(
        tmp_path / "q.toml", _ignore(expires="2026-11-21", reviewed="2026-06-01")
    )
    argv = ["--lock", str(lock), "--policy", str(last_day)]
    assert advisory_audit.main(argv, fetch=_fetch(_vuln()), today=TODAY) == 0


def test_ignore_names_one_advisory_of_one_package__SEC_304(tmp_path):
    lock = _write_lock(tmp_path / "uv.lock")
    argv = ["--lock", str(lock)]
    other_id = _write_policy(tmp_path / "a.toml", _ignore(vuln_id="PYSEC-other"))
    assert advisory_audit.main(argv + ["--policy", str(other_id)], _fetch(_vuln()), TODAY) == 1
    other_pkg = _write_policy(tmp_path / "b.toml", _ignore(package="another-pkg"))
    assert advisory_audit.main(argv + ["--policy", str(other_pkg)], _fetch(_vuln()), TODAY) == 1


def test_ignore_does_not_cover_a_high_advisory__SEC_304(tmp_path):
    # The owner decided the ignore list for unscored advisories only; a labelled high or
    # critical advisory with a fix stays a failure whatever the list says.
    lock = _write_lock(tmp_path / "uv.lock")
    policy = _write_policy(tmp_path / "policy.toml", _ignore())
    argv = ["--lock", str(lock), "--policy", str(policy)]
    assert advisory_audit.main(argv, _fetch(_vuln(label="HIGH")), TODAY) == 1


@pytest.mark.parametrize(
    "entry",
    [
        'package = "demo-pkg"\nreviewed = 2026-11-21\nexpires = 2027-01-31\n',  # no reason
        'package = "demo-pkg"\nreason = "r"\nexpires = 2027-01-31\n',  # no reviewed
        'package = "demo-pkg"\nreason = "r"\nreviewed = 2026-11-21\n',  # no expires
        'reason = "r"\nreviewed = 2026-11-21\nexpires = 2027-01-31\n',  # no package
        'package = "demo-pkg"\nreason = ""\nreviewed = 2026-11-21\nexpires = 2027-01-31\n',
        'package = "demo-pkg"\nreason = "r"\nreviewed = "soon"\nexpires = 2027-01-31\n',
    ],
)
def test_incomplete_ignore_entry_is_an_error__SEC_304(tmp_path, capsys, entry):
    lock = _write_lock(tmp_path / "uv.lock")
    policy = _write_policy(tmp_path / "policy.toml", '[advisory_ignore."PYSEC-demo-1"]\n' + entry)
    argv = ["--lock", str(lock), "--policy", str(policy)]
    assert advisory_audit.main(argv, fetch=_fetch(_vuln()), today=TODAY) == 2
    assert "advisory_ignore" in capsys.readouterr().out


def test_repository_policy_has_an_advisory_ignore_table__SEC_304():
    policy = tomllib.loads(POLICY.read_text(encoding="utf-8"))
    assert isinstance(policy["advisory_ignore"], dict)
    advisory_audit.load_ignores(POLICY)  # every entry is complete


GIT_ONLY = [
    {
        "package": {"ecosystem": "PyPI", "name": "demo-pkg"},
        "ranges": [
            {
                "type": "GIT",
                "repo": "https://example.invalid/demo",
                "events": [{"introduced": "0"}, {"fixed": "abc123"}],
            }
        ],
    }
]
VERSIONS_ONLY = [
    {"package": {"ecosystem": "PyPI", "name": "demo-pkg"}, "versions": ["1.0", "1.2.3"]}
]


@pytest.mark.parametrize("affected", [GIT_ONLY, VERSIONS_ONLY], ids=["git", "versions"])
@pytest.mark.parametrize("label", ["CRITICAL", None], ids=["critical", "unscored"])
def test_fix_recorded_only_as_git_or_versions_is_unknown_not_a_failure__SEC_304(
    tmp_path, capsys, affected, label
):
    found = _audit(_vuln(label=label, affected=affected))
    assert found.fixed is None and found.fix_unknown is True
    assert found.blocking is False
    assert found.line().startswith("WARN") and "fix status unknown" in found.line()
    lock = _write_lock(tmp_path / "uv.lock")
    policy = _write_policy(tmp_path / "policy.toml")
    argv = ["--lock", str(lock), "--policy", str(policy)]
    assert advisory_audit.main(argv, _fetch(_vuln(label=label, affected=affected)), TODAY) == 0
    out = capsys.readouterr().out
    assert "fix status unknown" in out and "need a human" in out


def test_a_real_range_without_a_fix_is_not_fix_unknown__SEC_304():
    found = _audit(
        _vuln(
            label="CRITICAL",
            affected=[
                {
                    "package": {"ecosystem": "PyPI", "name": "demo-pkg"},
                    "ranges": [{"type": "ECOSYSTEM", "events": [{"introduced": "0"}]}],
                    "versions": ["1.2.3"],
                }
            ],
        )
    )
    assert found.fix_unknown is False and "no fix available" in found.line()


def test_existing_fixtures_keep_their_verdicts__SEC_304():
    for name, blocking in (
        ("osv_high_fixed.json", True),
        ("osv_high_nofix.json", False),
        ("osv_moderate_fixed.json", False),
        ("osv_cvss_only.json", True),
        ("osv_old_branch_fix.json", False),
        ("osv_unscored.json", True),  # now a failure (R4-F10 a)
    ):
        vuln = json.loads((FIXTURES / name).read_text(encoding="utf-8"))
        found = advisory_audit.audit([("demo-pkg", "1.2.3")], _fetch(vuln))
        assert [a.blocking for a in found] == [blocking], name


# --- marker evaluation and the CI systems ------------------------------------------------------

LINUX = {"sys_platform": "linux", "platform_system": "Linux", "python_full_version": "3.13.1"}


@pytest.mark.parametrize(
    ("marker", "env_update", "expected"),
    [
        ("sys_platform == 'win32'", {"sys_platform": "win32"}, True),
        ("sys_platform == 'win32'", {}, False),
        ("sys_platform != 'emscripten'", {}, True),
        (
            "platform_system == 'Darwin' or sys_platform == 'win32'",
            {"platform_system": "Darwin"},
            True,
        ),
        (
            "sys_platform == 'win32' and python_full_version < '3.13'",
            {"sys_platform": "win32"},
            False,
        ),
        ("python_full_version < '3.13'", {"python_full_version": "3.12.4"}, True),
        ("python_full_version >= '3.12.4'", {"python_full_version": "3.12.10"}, True),
        ("python_full_version >= '3.12.4'", {"python_full_version": "3.12.3"}, False),
        ("python_version == '3.13'", {"python_version": "3.13"}, True),
        (
            "(sys_platform == 'win32' or sys_platform == 'linux') and python_version >= '3.12'",
            {},
            True,
        ),
        ("'win' in sys_platform", {"sys_platform": "win32"}, True),
        ("'win' not in sys_platform", {"sys_platform": "win32"}, False),
        ("implementation_name != 'PyPy'", {}, True),
        ("platform_python_implementation != 'PyPy'", {}, True),
        ("extra == 'crypto'", {}, False),
    ],
)
def test_marker_evaluation__SEC_301(marker, env_update, expected):
    env = {
        "implementation_name": "cpython",
        "platform_python_implementation": "CPython",
        "python_version": "3.12",
        "extra": "",
        **LINUX,
        **env_update,
    }
    assert _sc_markers.evaluate_marker(marker, env) is expected


@pytest.mark.parametrize("marker", ["sys_platform ===== 'x'", "unknown_var == 'x'", "(", ""])
def test_marker_that_cannot_be_read_raises__SEC_301(marker):
    with pytest.raises(_sc_markers.MarkerError):
        _sc_markers.evaluate_marker(marker, dict(LINUX))


def test_ci_systems_are_the_workflow_matrix__SEC_301():
    text = (REPO / ".github" / "workflows" / "ci.yml").read_text(encoding="utf-8")
    oses = re.search(r"os: \[([^\]]*)\]", text)
    pythons = re.search(r"python: \[([^\]]*)\]", text)
    assert oses and pythons
    assert [o.strip() for o in oses.group(1).split(",")] == list(_sc_markers.CI_RUNNERS)
    assert [p.strip().strip('"') for p in pythons.group(1).split(",")] == list(
        _sc_markers.CI_PYTHONS
    )
    sys_platforms = {env["sys_platform"] for env in _sc_markers.CI_ENVIRONMENTS}
    assert sys_platforms == {"linux", "win32", "darwin"}


def _lock(text: str) -> dict:
    return tomllib.loads(text)


def _pkg(name: str, deps: str = "", extra: str = "") -> str:
    return (
        f'[[package]]\nname = "{name}"\nversion = "1.0"\n'
        'source = { registry = "https://pypi.org/simple" }\n' + deps + extra + "\n"
    )


def test_ci_installed_follows_markers_groups_and_extras__SEC_301():
    lock = _lock(
        '[[package]]\nname = "root"\nversion = "0"\nsource = { virtual = "." }\n'
        'dependencies = [{ name = "a" }, { name = "f", extra = ["crypto"] },'
        ' { name = "w", marker = "sys_platform == \'win32\'" }]\n'
        '[package.optional-dependencies]\nfancy = [{ name = "extra-only" }]\n'
        '[package.dev-dependencies]\ndev = [{ name = "d" }]\ndocs = [{ name = "doc-only" }]\n'
        + _pkg(
            "a",
            'dependencies = [{ name = "js", marker = "sys_platform == \'emscripten\'" },'
            ' { name = "old", marker = "python_full_version < \'3.13\'" },'
            ' { name = "never", marker = "python_full_version < \'3.10\'" }]\n',
        )
        + _pkg("f", extra='[package.optional-dependencies]\ncrypto = [{ name = "cryptog" }]\n')
        + "".join(
            _pkg(n)
            for n in ("w", "d", "doc-only", "extra-only", "js", "old", "never", "cryptog", "orphan")
        )
    )
    installed, unreadable = _sc_markers.ci_installed(lock)
    assert installed == {"root", "a", "f", "cryptog", "w", "d", "old"}
    assert unreadable == []
    not_installed = {"doc-only", "extra-only", "js", "never", "orphan"}
    assert not (installed & not_installed)


def test_ci_installed_fails_closed_on_an_unreadable_marker__SEC_301():
    lock = _lock(
        '[[package]]\nname = "root"\nversion = "0"\nsource = { virtual = "." }\n'
        'dependencies = [{ name = "a", marker = "sys_platform ~~ 1" }]\n' + _pkg("a")
    )
    installed, unreadable = _sc_markers.ci_installed(lock)
    assert "a" not in installed
    assert unreadable == ["sys_platform ~~ 1"]


def test_real_locks_install_everything_but_the_reviewed_packages__SEC_301():
    policy = tomllib.loads(POLICY.read_text(encoding="utf-8"))
    unscanned = {_sc_markers.normalize_name(n) for n in policy.get("licence_unscanned", {})}
    for path in (REPO / "uv.lock", RUNTIME_LOCK):
        lock = tomllib.loads(path.read_text(encoding="utf-8"))
        installed, unreadable = _sc_markers.ci_installed(lock)
        assert unreadable == []
        names = {_sc_markers.normalize_name(p["name"]) for p in lock["package"]}
        assert names - installed == unscanned, path  # what no system installs is what is reviewed
        assert {"pywin32", "colorama", "pytest", "mcp"} & names <= installed


# --- unscanned packages ------------------------------------------------------------------------

UNSCANNED_LOCK = (
    '[[package]]\nname = "root"\nversion = "0"\nsource = { virtual = "." }\n'
    'dependencies = [{ name = "js-only", marker = "sys_platform == \'emscripten\'" }]\n'
    + _pkg("js-only")
)


def _scan_policy(tmp_path: Path, unscanned: str = "") -> Path:
    base = POLICY.read_text(encoding="utf-8")
    path = tmp_path / "policy.toml"
    path.write_text(base + "\n" + unscanned, encoding="utf-8")
    return path


def _scan(tmp_path: Path, unscanned: str = "", lock_text: str = UNSCANNED_LOCK) -> int:
    lock = tmp_path / "uv.lock"
    lock.write_text(lock_text, encoding="utf-8")
    argv = ["--policy", str(_scan_policy(tmp_path, unscanned)), "--lock", str(lock)]
    return licence_scan.main(argv)


def test_a_package_no_ci_system_installs_fails_unless_reviewed__SEC_301(tmp_path, capsys):
    assert _scan(tmp_path) == 1
    out = capsys.readouterr().out
    assert "FAIL js-only" in out and "licence_unscanned" in out


def test_a_reviewed_unscanned_entry_passes_and_is_printed__SEC_301(tmp_path, capsys):
    entry = (
        '[licence_unscanned.js-only]\nreason = "installs only on emscripten"\n'
        "reviewed = 2026-11-21\n"
    )
    assert _scan(tmp_path, entry) == 0
    out = capsys.readouterr().out
    assert "installed by no CI system" in out and "js-only" in out
    assert "installs only on emscripten" in out


def test_unscanned_entry_with_a_recorded_licence_is_checked__SEC_301(tmp_path, capsys):
    gpl = (
        '[licence_unscanned.js-only]\nreason = "emscripten only"\nreviewed = 2026-11-21\n'
        'licence = "GPL-3.0-only"\n'
    )
    assert _scan(tmp_path, gpl) == 1
    assert "GPL-3.0-only" in capsys.readouterr().out
    mit = gpl.replace("GPL-3.0-only", "MIT")
    assert _scan(tmp_path, mit) == 0


@pytest.mark.parametrize(
    "body",
    [
        "reviewed = 2026-11-21\n",
        'reason = "r"\n',
        'reason = ""\nreviewed = 2026-11-21\n',
        'reason = "r"\nreviewed = "yesterday"\n',
    ],
)
def test_incomplete_unscanned_entry_is_an_error__SEC_301(tmp_path, capsys, body):
    assert _scan(tmp_path, "[licence_unscanned.js-only]\n" + body) == 2
    assert "licence_unscanned" in capsys.readouterr().out


def test_a_stale_unscanned_entry_is_noted_not_failed__SEC_301(tmp_path, capsys):
    stale = (
        '[licence_unscanned.gone]\nreason = "r"\nreviewed = 2026-11-21\n'
        '[licence_unscanned.js-only]\nreason = "r"\nreviewed = 2026-11-21\n'
    )
    assert _scan(tmp_path, stale) == 0
    out = capsys.readouterr().out
    assert "stale" in out and "gone" in out


def test_a_package_reached_on_another_system_is_listed_not_failed__SEC_301(tmp_path, capsys):
    lock = (
        '[[package]]\nname = "root"\nversion = "0"\nsource = { virtual = "." }\n'
        'dependencies = [{ name = "win-only", marker = "sys_platform == \'win32\'" }]\n'
        + _pkg("win-only")
    )
    assert _scan(tmp_path, lock_text=lock) == 0
    out = capsys.readouterr().out
    assert "locked but not installed on this system" in out and "win-only" in out
    assert "installed by no CI system" not in out


def test_repository_policy_entries_are_reviewed_and_not_stale__SEC_301(licence_run):
    """Every `[licence_unscanned]` entry of the repository names a package that no CI system
    installs (the scan prints a stale one), carries a reason and a review date, and the scan
    of the repository names each. The package names are read, not listed here."""
    policy = tomllib.loads(POLICY.read_text(encoding="utf-8"))
    entries = policy.get("licence_unscanned", {})
    assert entries, "the repository has a package that no CI system installs"
    for name, entry in entries.items():
        assert entry["reason"].strip(), name
        assert isinstance(entry["reviewed"], datetime.date), name
        assert entry["reviewed"] <= datetime.date.today(), name
        assert name in licence_run.out, name
    assert licence_run.code == 0
    assert "installed by no CI system" in licence_run.out
    assert "stale" not in licence_run.out


# --- contradicting licence text ----------------------------------------------------------------


@pytest.fixture(scope="module")
def policy():
    return licence_scan.load_policy()


@pytest.mark.parametrize(
    "text",
    ["GPL", "GNU General Public License v3", "AGPL-3.0", "Proprietary", "MPL 2.0", "Apache 2.0"],
)
def test_licence_text_against_a_contradicting_classifier_is_unknown__SEC_301(policy, text):
    verdict = licence_scan.evaluate(None, [MIT_CLASSIFIER], "foo", policy, licence_text=text)
    assert verdict.ok is False
    assert verdict.reason.startswith("unknown")
    assert "License" in verdict.reason and text in verdict.reason


@pytest.mark.parametrize(
    ("text", "classifiers"),
    [
        ("MIT", [MIT_CLASSIFIER]),
        ("MIT License", [MIT_CLASSIFIER]),
        (
            "The MIT License (MIT)\n\nCopyright (c) someone. Permission is hereby granted...",
            [MIT_CLASSIFIER],
        ),
        ("BSD", ["License :: OSI Approved :: BSD License"]),
        ("Apache License, Version 2.0", ["License :: OSI Approved :: Apache Software License"]),
        ("see LICENSE file", [MIT_CLASSIFIER]),
        ("", [MIT_CLASSIFIER]),
        (None, [MIT_CLASSIFIER]),
    ],
)
def test_licence_text_that_agrees_or_names_nothing_passes__SEC_301(policy, text, classifiers):
    verdict = licence_scan.evaluate(None, classifiers, "foo", policy, licence_text=text)
    assert verdict.ok is True, verdict.reason


def test_licence_text_is_ignored_when_an_expression_exists__SEC_301(policy):
    verdict = licence_scan.evaluate("MIT", [], "foo", policy, licence_text="GPL")
    assert verdict.ok is True


def test_scan_environment_fails_gpl_text_with_an_mit_classifier__SEC_301(policy, monkeypatch):
    class FakeMetadata(dict):
        def get_all(self, key, default=None):
            return self.get(key, default)

    def dist(name, licence):
        class FakeDist:
            version = "1.0"
            metadata = FakeMetadata(
                {"Name": name, "License": licence, "Classifier": [MIT_CLASSIFIER]}
            )

        return FakeDist()

    monkeypatch.setattr(
        licence_scan.importlib.metadata,
        "distributions",
        lambda: [dist("liar", "GPL"), dist("honest", "MIT License")],
    )
    findings = {f.name: f for f in licence_scan.scan_environment(policy)}
    assert findings["liar"].ok is False and "unknown" in findings["liar"].reason
    assert findings["honest"].ok is True


# --- first-party wheel exception (PLG-168) -----------------------------------------------------


def test_first_party_exception_cites_plg_168__SEC_300__PLG_168(runtime_lock_run):
    assert runtime_lock_run.code == 0
    notes = [line for line in runtime_lock_run.out.splitlines() if "first-party wheel" in line]
    assert notes and all("PLG-168" in line for line in notes)


def _readme_policy_example() -> str:
    """The fenced `toml` block under "Adding a reviewed entry" in `supply-chain/README.md`."""
    text = README.read_text(encoding="utf-8")
    section = text[text.index("### Adding a reviewed entry") :]
    return re.search(r"```toml\n(.*?)```", section, re.S).group(1)  # type: ignore[union-attr]


def test_readme_example_entries_are_accepted_by_the_loaders__SEC_301__SEC_304(tmp_path):
    """The README shows how to add a reviewed entry; the entries it shows must load. A field the
    loaders need and the README leaves out (or a renamed table) makes the loaders refuse it."""
    policy = _write_policy(tmp_path / "policy.toml", _readme_policy_example())
    scan = licence_scan.load_policy(policy)
    assert "some-package" in scan.unscanned
    ignores = advisory_audit.load_ignores(policy)
    assert ignores["PYSEC-2026-1"].package == "some-package"
    # And each field of the first entry is needed: without one the loader refuses the entry.
    example = _readme_policy_example().splitlines()
    for field in ("reason", "reviewed"):
        first = next(i for i, line in enumerate(example) if line.startswith(f"{field} ="))
        broken = "\n".join(example[:first] + example[first + 1 :]) + "\n"
        with pytest.raises(PolicyError):
            licence_scan.load_policy(_write_policy(tmp_path / f"no-{field}.toml", broken))


# --- review strict-F1 to F3 (coordinator, 2026-11-21) -------------------------------------------


def test_runtime_lock_reach_does_not_count_as_ci_installed__SEC_301(tmp_path):
    # strict-F1: CI installs only the first (root) lock; a package that only the runtime lock
    # names is installed by no CI system and needs a reviewed entry.
    root = tmp_path / "root.lock"
    root.write_text(
        'version = 1\n[[package]]\nname = "root"\nversion = "0"\nsource = { virtual = "." }\n'
        'dependencies = [{ name = "a" }]\n\n' + _pkg("a"),
        encoding="utf-8",
    )
    runtime = tmp_path / "runtime.lock"
    runtime.write_text(
        'version = 1\n[[package]]\nname = "rt"\nversion = "0"\nsource = { virtual = "." }\n'
        'dependencies = [{ name = "a" }, { name = "only-runtime" }]\n\n'
        + _pkg("a")
        + _pkg("only-runtime"),
        encoding="utf-8",
    )
    names, _ = licence_scan.installed_by_no_ci_system([root, runtime])
    assert "only-runtime" in names and "a" not in names


@pytest.mark.parametrize(
    "text",
    [
        "Eclipse Public License 2.0",
        "EPL-2.0",
        "EUPL-1.2",
        "European Union Public Licence",
        "CDDL-1.0",
        "Elastic License 2.0",
        "Creative Commons Attribution-NonCommercial",
        "Artistic License 2.0",
    ],
)
def test_more_licence_families_contradict_an_mit_classifier__SEC_301(policy, text):
    # strict-F2: texts outside the first family list were not compared.
    verdict = licence_scan.evaluate(None, [MIT_CLASSIFIER], "foo", policy, licence_text=text)
    assert verdict.ok is False and verdict.reason.startswith("unknown")


@pytest.mark.parametrize(
    ("reviewed", "expires"),
    [
        ("2026-11-21", "2026-11-20"),  # expires before it was reviewed
        ("2999-01-01", "2999-02-01"),  # reviewed in the future
        ("2026-11-21", "9999-12-31"),  # never really expires
    ],
)
def test_ignore_entry_dates_are_checked__SEC_304(tmp_path, reviewed, expires):
    # strict-F3: an entry must be reviewed already and expire within a year of its review.
    policy = _write_policy(
        tmp_path / "policy.toml",
        '[advisory_ignore."PYSEC-demo-1"]\npackage = "demo-pkg"\nreason = "r"\n'
        f"reviewed = {reviewed}\nexpires = {expires}\n",
    )
    with pytest.raises(advisory_audit.PolicyError):
        advisory_audit.load_ignores(policy)
