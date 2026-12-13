"""Supply-chain checks, part 1: licence scan, review register, advisory audit, source scans.

The lock-file checks (hashes, wheels, cutoff, closure) are in test_lock_checks.py.
"""

import ast
import dataclasses
import datetime
import json
import re
import sys
import tomllib
from pathlib import Path

import pytest

from tests.support import repo_parse

REPO = Path(__file__).resolve().parents[2]
SC_DIR = REPO / "tools" / "supply_chain"
FIXTURES = Path(__file__).resolve().parent / "fixtures"
SRC = REPO / "src" / "retrellysrag"

if str(SC_DIR) not in sys.path:
    sys.path.insert(0, str(SC_DIR))

import advisory_audit  # noqa: E402
import licence_scan  # noqa: E402
import lock_checks  # noqa: E402
import register_check  # noqa: E402

# --- licence rules (SEC-301, MST-022, ING-122, TIR-282, D-045) -------------------------------


@pytest.fixture(scope="module")
def policy():
    return licence_scan.load_policy()


MIT_CLASSIFIER = "License :: OSI Approved :: MIT License"

LICENCE_CASES = [
    # (expression, classifiers, name, expected_ok, reason fragment or None)
    ("MIT", [], "foo", True, None),
    ("GPL-3.0-only", [], "foo", False, "GPL-3.0-only"),
    ("MIT OR GPL-3.0-only", [], "foo", True, None),
    ("MIT AND GPL-3.0-only", [], "foo", False, "GPL-3.0-only"),
    ("(MIT OR GPL-3.0-only) AND BSD-3-Clause", [], "foo", True, None),
    ("(GPL-3.0-only OR AGPL-3.0-only) AND MIT", [], "foo", False, None),
    ("Apache-2.0 OR BSD-3-Clause", [], "foo", True, None),
    ("MIT-0", [], "foo", True, None),
    ("PSF-2.0", [], "foo", True, None),
    # D-115: regex's own expression passes; CNRI-Python alone and beside a failing part
    ("Apache-2.0 AND CNRI-Python", [], "regex", True, None),
    ("CNRI-Python", [], "foo", True, None),
    ("CNRI-Python AND GPL-3.0-only", [], "foo", False, "GPL-3.0-only"),
    ("GPL-2.0-only WITH Classpath-exception-2.0", [], "foo", False, None),
    ("LicenseRef-Proprietary", [], "foo", False, None),
    ("MPL-2.0", [], "foo", False, "MPL-2.0"),
    ("MPL-2.0", [], "certifi", True, None),
    ("MPL-2.0 AND MIT", [], "tqdm", True, None),
    ("MPL-2.0 AND MIT", [], "foo", False, "MPL-2.0"),
    ("MIT OR MPL-2.0", [], "foo", True, None),
    (None, [MIT_CLASSIFIER], "foo", True, None),
    (None, ["License :: OSI Approved :: Apache Software License"], "foo", True, None),
    (
        None,
        ["License :: OSI Approved :: GNU General Public License v3 (GPLv3)"],
        "foo",
        False,
        None,
    ),
    (None, [MIT_CLASSIFIER, "License :: DFSG approved"], "foo", True, None),
    (
        None,
        [MIT_CLASSIFIER, "License :: OSI Approved :: GNU Affero General Public License v3"],
        "foo",
        False,
        None,
    ),
    (None, ["License :: OSI Approved :: Mozilla Public License 2.0 (MPL 2.0)"], "foo", False, None),
    (
        None,
        ["License :: OSI Approved :: Mozilla Public License 2.0 (MPL 2.0)"],
        "certifi",
        True,
        None,
    ),
    (None, [], "foo", False, "unknown"),
    ("", [], "foo", False, "unknown"),
    (None, ["Programming Language :: Python :: 3"], "foo", False, "unknown"),
    # a denied name fails whatever its licence says
    ("MIT", [], "pymupdf", False, "denied"),
    ("MIT", [], "leidenalg", False, "denied"),
    ("MIT", [], "litellm", False, "denied"),
    ("MIT", [], "LiteLLM", False, "denied"),
    ("MIT", [], "python_igraph", False, "denied"),
    ("MIT", [], "llama-cpp-python", False, "denied"),
]


@pytest.mark.parametrize(("expression", "classifiers", "name", "ok", "fragment"), LICENCE_CASES)
def test_licence_rules__SEC_301(policy, expression, classifiers, name, ok, fragment):
    verdict = licence_scan.evaluate(expression, classifiers, name, policy)
    assert verdict.ok is ok, verdict.reason
    if fragment:
        assert fragment in verdict.reason
    assert verdict.reason


def test_policy_lists_match_the_specs__SEC_301__ING_122__TIR_282__SEC_302(policy):
    assert policy.allow == {
        "MIT", "MIT-0", "MIT-CMU", "Apache-2.0", "BSD-2-Clause", "BSD-3-Clause", "0BSD", "ISC",
        "PSF-2.0", "Zlib", "CC0-1.0", "CNRI-Python",
    }  # fmt: skip
    assert set(policy.mpl_approved) == {"certifi", "tqdm"}  # D-045
    # D-119: MPL-2.0 crates inside hf-xet's wheels, named beside the list of packages
    assert set(policy.mpl_bundled) == {"colored", "option-ext"}
    assert {c.wheel for c in policy.mpl_bundled.values()} == {"hf-xet"}
    for name in (
        "pymupdf", "pymupdf4llm", "pymupdf-layout", "ebooklib", "extract-msg", "pandoc",
        "pygit2", "pathspec", "ocrmypdf", "pikepdf",  # ING-122
        "leidenalg", "python-igraph", "cdlib", "graph-tool",  # TIR-282
        "litellm",  # SEC-302
        "llama-cpp-python",  # MOD-251
    ):  # fmt: skip
        assert name in policy.deny, name
    raw = tomllib.loads((REPO / "supply-chain" / "policy.toml").read_text(encoding="utf-8"))
    for name, condition in raw["mpl_approved"].items():
        assert "unmodified" in condition and "not vendored" in condition, name
    for name, entry in raw["mpl_bundled"].items():
        condition = entry["condition"]
        assert "unmodified" in condition and "not vendored" in condition, name
        assert "MPL-2.0" in entry["licence"], name


def test_environment_passes_licence_scan__MST_022(environment_findings):
    findings = environment_findings
    assert findings, "the environment scan found no distribution at all"
    failures = [f for f in findings if not f.ok]
    assert failures == [], [(f.name, f.reason) for f in failures]
    names = {licence_scan.normalize_name(f.name) for f in findings}
    assert {"mcp", "filelock", "psutil", "tomlkit", "pytest"} <= names


def test_environment_scan_fails_a_denied_distribution__SEC_301(policy, monkeypatch):
    class FakeMetadata(dict):
        def get_all(self, key, default=None):
            return self.get(key, default)

    class FakeDist:
        version = "1.0"
        metadata = FakeMetadata({"Name": "PyMuPDF", "License-Expression": "AGPL-3.0-only"})

    monkeypatch.setattr(licence_scan.importlib.metadata, "distributions", lambda: [FakeDist()])
    findings = licence_scan.scan_environment(policy)
    assert [f.ok for f in findings] == [False]


def test_licence_scan_main_exit_codes__SEC_301(licence_run, policy):
    assert licence_run.code == 0
    out = licence_run.out
    assert "licence scan: 0 failures" in out
    # A lock package no CI system installs is listed with its review (SEC-301, strict list).
    assert "installed by no CI system" in out
    if sys.platform != "win32":
        # Lock packages another CI system installs (pywin32) are named; Windows installs all.
        assert "not installed on this system" in out
    # Every package of the policy's reviewed list is named in the run (the lists agree).
    for name in policy.unscanned:
        assert name in out, name


def test_licence_source_order__SEC_301():
    """Expression first, then a License field that is an SPDX expression, then classifiers."""
    pick = licence_scan.read_licence
    assert pick({"License-Expression": "MIT", "License": "GPL-3.0-only"}, []) == ("MIT", [])
    assert pick({"License": "BSD-3-Clause"}, []) == ("BSD-3-Clause", [])
    # a free-text License field is not an expression: fall back to the classifiers
    text = "The MIT License (MIT)\n\nCopyright ..."
    assert pick({"License": text}, [MIT_CLASSIFIER]) == (None, [MIT_CLASSIFIER])
    assert pick({"License": "MIT License"}, [MIT_CLASSIFIER]) == (None, [MIT_CLASSIFIER])
    assert pick({}, ["Programming Language :: Python", MIT_CLASSIFIER]) == (None, [MIT_CLASSIFIER])


# --- review register (SEC-302) ---------------------------------------------------------------


def test_register_covers_direct_dependencies__SEC_302(register_run):
    assert register_run.code == 0
    assert "register: 0 problems" in register_run.out
    assert "unreviewed release history" not in register_run.out
    registered = tomllib.loads(
        (REPO / "supply-chain" / "register.toml").read_text(encoding="utf-8")
    )
    assert all(entry["release_history_checked"] is True for entry in registered.values())


def test_register_fails_for_a_dependency_without_entry__SEC_302(capsys):
    code = register_check.main(
        [
            "--pyproject", str(FIXTURES / "pyproject_two_deps.toml"),
            "--register", str(FIXTURES / "register_small.toml"),
        ]
    )  # fmt: skip
    out = capsys.readouterr().out
    assert code == 1
    assert "foo" in out
    for covered in ("a", "b", "pywinpty", "some-tool"):  # normalised names, groups, includes
        assert f"missing entry: {covered}\n" not in out


def test_register_fails_for_an_incomplete_entry__SEC_302(capsys):
    code = register_check.main(
        [
            "--pyproject", str(FIXTURES / "pyproject_two_deps.toml"),
            "--register", str(FIXTURES / "register_incomplete.toml"),
        ]
    )  # fmt: skip
    out = capsys.readouterr().out
    assert code == 1
    assert "foo" in out and "release_history_checked" in out and "reviewed" in out
    assert "missing entry" not in out


def test_register_entry_values_are_typed__SEC_302(tmp_path, capsys):
    register = tmp_path / "register.toml"
    register.write_text(
        (FIXTURES / "register_small.toml").read_text(encoding="utf-8")
        + '\n[foo]\nlicence = "MIT"\nmaintainer = ""\nrelease_history_checked = "yes"\n'
        'runs_code_at_install = false\nsize_bytes = -5\nreviewed = "yesterday"\n',
        encoding="utf-8",
    )
    code = register_check.main(
        ["--pyproject", str(FIXTURES / "pyproject_two_deps.toml"), "--register", str(register)]
    )
    out = capsys.readouterr().out
    assert code == 1
    for field in ("maintainer", "release_history_checked", "size_bytes", "reviewed"):
        assert field in out


def test_register_licences_pass_the_policy__SEC_302__SEC_301(policy):
    register = tomllib.loads((REPO / "supply-chain" / "register.toml").read_text(encoding="utf-8"))
    assert register
    for name, entry in register.items():
        verdict = licence_scan.evaluate(entry["licence"], [], name, policy)
        assert verdict.ok, (name, verdict.reason)


# --- advisory audit (SEC-304) ----------------------------------------------------------------

PKG = ("demo-pkg", "1.2.3")


def load_fixture(name: str) -> dict:
    return json.loads((FIXTURES / name).read_text(encoding="utf-8"))


def make_fetch(vulns: dict[str, dict], hits: dict[str, list[str]]):
    """A fake OSV: `hits` maps a package name to the vulnerability ids found for it."""
    calls: list[tuple[str, dict]] = []

    def fetch(url: str, payload: dict) -> dict:
        calls.append((url, payload))
        if url.endswith("/v1/querybatch"):
            results = []
            for query in payload["queries"]:
                ids = hits.get(query["package"]["name"], [])
                results.append(
                    {"vulns": [{"id": i, "modified": "2026-01-01T00:00:00Z"} for i in ids]}
                )
            return {"results": results}
        assert url.rsplit("/v1/vulns/", 1)[-1] in vulns, url
        assert payload == {}
        return vulns[url.rsplit("/", 1)[-1]]

    fetch.calls = calls
    return fetch


def audit_one(fixture: str, version: str = PKG[1]):
    vuln = load_fixture(fixture)
    fetch = make_fetch({vuln["id"]: vuln}, {PKG[0]: [vuln["id"]]})
    found = advisory_audit.audit([(PKG[0], version)], fetch)
    return found, fetch


def test_advisory_audit__SEC_304():
    found, fetch = audit_one("osv_high_fixed.json")
    assert [a.blocking for a in found] == [True]
    assert found[0].severity == "HIGH" and found[0].fixed == "1.2.4"
    assert found[0].package == "demo-pkg" and found[0].version == "1.2.3"

    found, _ = audit_one("osv_high_nofix.json")
    assert [a.blocking for a in found] == [False]
    assert found[0].fixed is None and "no fix" in found[0].line()

    found, _ = audit_one("osv_moderate_fixed.json")
    assert [a.blocking for a in found] == [False]

    found, _ = audit_one("osv_cvss_only.json")  # CVSS 7.5, no severity word
    assert [a.blocking for a in found] == [True]
    assert found[0].severity == "HIGH" and found[0].score == 7.5

    # one batch query for all packages; one detail query per distinct vulnerability
    urls = [u for u, _ in fetch.calls]
    assert urls[0].endswith("/v1/querybatch")
    assert fetch.calls[0][1]["queries"] == [
        {"package": {"name": "demo-pkg", "ecosystem": "PyPI"}, "version": "1.2.3"}
    ]


def test_advisory_audit_fix_must_be_above_locked_version__SEC_304():
    found, _ = audit_one("osv_old_branch_fix.json")  # fixed only in 0.9.1; locked is 1.2.3
    assert found[0].severity == "CRITICAL" and found[0].fixed is None
    assert [a.blocking for a in found] == [False]


def test_advisory_audit_unscored_with_a_fix_fails__SEC_304():
    # R4-F10 a (owner, 2026-11-21): an unscored advisory with a fix is a failure, not a warning.
    # The ignore list and the no-fix case are tested in test_supply_chain_strict.py.
    found, _ = audit_one("osv_unscored.json")
    assert found[0].severity == "UNKNOWN"
    assert found[0].blocking is True
    assert "unscored" in found[0].line()


def test_advisory_audit_clean_and_batching__SEC_304():
    fetch = make_fetch({}, {})
    packages = [("a", "1.0"), ("b", "2.0")]
    assert advisory_audit.audit(packages, fetch) == []
    assert len(fetch.calls) == 1  # clean packages need no detail query


def test_advisory_audit_follows_next_page_token__SEC_304():
    vuln = load_fixture("osv_high_fixed.json")
    pages = iter(
        [
            {"results": [{"vulns": [], "next_page_token": "tok"}]},
            {"results": [{"vulns": [{"id": vuln["id"]}]}]},
        ]
    )
    seen = []

    def fetch(url, payload):
        if url.endswith("/v1/querybatch"):
            seen.append(payload["queries"][0].get("page_token"))
            return next(pages)
        return vuln

    found = advisory_audit.audit([PKG], fetch)
    assert seen == [None, "tok"] and len(found) == 1


@pytest.mark.parametrize(
    ("vector", "score"),
    [
        ("CVSS:3.1/AV:N/AC:L/PR:N/UI:N/S:U/C:H/I:N/A:N", 7.5),
        ("CVSS:3.1/AV:N/AC:L/PR:N/UI:N/S:U/C:H/I:H/A:H", 9.8),
        ("CVSS:3.1/AV:N/AC:L/PR:N/UI:N/S:C/C:H/I:H/A:H", 10.0),
        ("CVSS:3.0/AV:L/AC:H/PR:L/UI:R/S:U/C:L/I:L/A:N", 3.3),
        ("CVSS:3.1/AV:N/AC:L/PR:N/UI:N/S:U/C:N/I:N/A:N", 0.0),
    ],
)
def test_cvss_v3_base_score__SEC_304(vector, score):
    assert advisory_audit.cvss3_score(vector) == score


def test_cvss_unsupported_vector_has_no_score__SEC_304():
    assert advisory_audit.cvss3_score("CVSS:4.0/AV:N/AC:L") is None
    assert advisory_audit.cvss3_score("not a vector") is None


def test_version_order_for_fix_comparison__SEC_304():
    above = advisory_audit.version_above
    assert above("1.2.4", "1.2.3")
    assert above("1.10", "1.9")
    assert above("2.0", "1.9.9")
    assert not above("1.2.3", "1.2.3")
    assert not above("1.2", "1.2.0")
    assert not above("0.9.1", "1.2.3")


def test_default_fetch_posts_and_gets_json__SEC_304(monkeypatch):
    seen = []

    class Response:
        def __init__(self, body: bytes):
            self.body = body

        def read(self):
            return self.body

        def __enter__(self):
            return self

        def __exit__(self, *exc):
            return False

    def fake_urlopen(request, timeout=None):
        seen.append((request.get_method(), request.full_url, request.data))
        return Response(b'{"ok": true}')

    monkeypatch.setattr(advisory_audit.urllib.request, "urlopen", fake_urlopen)
    assert advisory_audit.default_fetch("https://api.osv.dev/v1/querybatch", {"queries": []}) == {
        "ok": True
    }
    assert advisory_audit.default_fetch("https://api.osv.dev/v1/vulns/X", {}) == {"ok": True}
    assert seen[0][0] == "POST" and json.loads(seen[0][2]) == {"queries": []}
    assert seen[1][0] == "GET" and seen[1][2] is None


def test_advisory_main_uses_the_lock_and_reports__SEC_304(monkeypatch, capsys):
    vuln = load_fixture("osv_high_fixed.json")
    vuln["affected"][0]["package"]["name"] = "b"
    vuln["affected"][0]["ranges"][0]["events"][1]["fixed"] = "2.1"
    lock = tomllib.loads((FIXTURES / "lock_small.toml").read_text(encoding="utf-8"))
    names = {p["name"] for p in lock["package"] if "registry" in p["source"]}
    assert names == {"a", "b", "c", "d", "e", "f", "g", "h"}  # the project itself is not queried
    fetch = make_fetch({vuln["id"]: vuln}, {"b": [vuln["id"]]})
    assert advisory_audit.main(["--lock", str(FIXTURES / "lock_small.toml")], fetch=fetch) == 1
    out = capsys.readouterr().out
    assert "FAIL b==2.0 GHSA-demo-high-fixed" in out and "queried 8 packages" in out
    clean = make_fetch({}, {})
    assert advisory_audit.main(["--lock", str(FIXTURES / "lock_small.toml")], fetch=clean) == 0


# --- source scans over src/ (MST-143, MOD-251, SEC-305) --------------------------------------

WORD_VECTOR_LIBS = {"gensim", "fasttext", "glove", "glove_python", "glove_python_binary"}
TRAIN_CALLS = {"train", "build_vocab", "Word2Vec"}


def python_files(root: Path) -> list[Path]:
    return repo_parse.python_files(root)


def imported_modules(tree: ast.AST) -> set[str]:
    found: set[str] = set()
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            found.update(alias.name.split(".")[0] for alias in node.names)
        elif isinstance(node, ast.ImportFrom) and node.module and node.level == 0:
            found.add(node.module.split(".")[0])
    return found


def called_name(call: ast.Call) -> str | None:
    func = call.func
    if isinstance(func, ast.Name):
        return func.id
    if isinstance(func, ast.Attribute):
        return func.attr
    return None


def scan_word_vector_training(root: Path) -> list[str]:
    problems = []
    for path in python_files(root):
        tree = repo_parse.parsed(path)
        for module in sorted(imported_modules(tree) & WORD_VECTOR_LIBS):
            problems.append(f"{path.name}: imports {module}")
        for node in ast.walk(tree):
            if isinstance(node, ast.Call) and called_name(node) in TRAIN_CALLS:
                problems.append(f"{path.name}:{node.lineno}: calls {called_name(node)}")
    return problems


def scan_llama_imports(root: Path) -> list[str]:
    problems = []
    for path in python_files(root):
        tree = repo_parse.parsed(path)
        if "llama_cpp" in imported_modules(tree):
            problems.append(f"{path.name}: imports llama_cpp")
    return problems


SUBPROCESS_FUNCS = {"run", "Popen", "call", "check_call", "check_output", "system", "popen"}
INSTALL_TOKENS = {"pip", "pip3", "install"}


def string_tokens(node: ast.AST) -> set[str]:
    import re

    tokens: set[str] = set()
    for child in ast.walk(node):
        if isinstance(child, ast.Constant) and isinstance(child.value, str):
            tokens.update(re.findall(r"[a-z0-9]+", child.value.lower()))
    return tokens


_PATH_LOADERS = {"spec_from_file_location", "exec_module", "load_module", "SourceFileLoader"}
_BUILTIN_EXEC = {"exec", "eval", "__import__"}


def import_aliases(tree: ast.AST) -> dict[str, str]:
    """Local name -> dotted origin: `import a.b as c`, `import a.b`, `from m import n as k`."""
    aliases: dict[str, str] = {}
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            for alias in node.names:
                if alias.asname:
                    aliases[alias.asname] = alias.name
                else:
                    root = alias.name.split(".")[0]
                    aliases[root] = root
        elif isinstance(node, ast.ImportFrom) and node.module and node.level == 0:
            for alias in node.names:
                aliases[alias.asname or alias.name] = f"{node.module}.{alias.name}"
    return aliases


def qualified(node: ast.AST, aliases: dict[str, str]) -> str | None:
    """The dotted name an expression refers to, with import aliases resolved (FT-F4)."""
    if isinstance(node, ast.Name):
        return aliases.get(node.id, node.id)
    if isinstance(node, ast.Attribute):
        base = qualified(node.value, aliases)
        return f"{base}.{node.attr}" if base else None
    return None


def _literal(node: ast.AST) -> bool:
    if isinstance(node, ast.Constant):
        return True
    if isinstance(node, ast.List | ast.Tuple):
        return all(_literal(item) for item in node.elts)
    return False


def _changes_sys_path(node: ast.AST, aliases: dict[str, str]) -> bool:
    """`sys.path` changed to something computed: a method call, `+=`, a slice or a plain assign."""
    if isinstance(node, ast.Call):
        target = qualified(node.func, aliases) or ""
        if target.startswith("sys.path.") and target.rsplit(".", 1)[-1] in {
            "insert",
            "append",
            "extend",
        }:
            return bool(node.args) and not _literal(node.args[-1])
        return False
    if isinstance(node, ast.AugAssign):
        return qualified(node.target, aliases) == "sys.path" and not _literal(node.value)
    if isinstance(node, ast.Assign):
        for target in node.targets:
            inner = target.value if isinstance(target, ast.Subscript) else target
            if qualified(inner, aliases) == "sys.path" and not _literal(node.value):
                return True
    return False


def scan_runtime_code_loading(root: Path) -> list[str]:
    """SEC-305: nothing in src/ installs, execs or imports fetched code."""
    problems = []
    for path in python_files(root):
        in_engine = "engine" in path.relative_to(root).parts[:1]
        tree = repo_parse.parsed(path)
        aliases = import_aliases(tree)
        for node in ast.walk(tree):
            where = f"{path.name}:{getattr(node, 'lineno', 0)}"
            if isinstance(node, ast.Import | ast.ImportFrom) and "runpy" in imported_modules(node):
                problems.append(f"{where}: imports runpy")
            if _changes_sys_path(node, aliases):
                problems.append(f"{where}: changes sys.path to a computed path")
            if not isinstance(node, ast.Call):
                continue
            target = qualified(node.func, aliases) or ""
            name = target.rsplit(".", 1)[-1] if target else called_name(node)
            builtin = target.removeprefix("builtins.")
            if builtin in _BUILTIN_EXEC and target in {builtin, f"builtins.{builtin}"}:
                problems.append(f"{where}: calls {builtin}")
            if target in {"compile", "builtins.compile"}:
                first = node.args[0] if node.args else None
                if not (isinstance(first, ast.Constant) and isinstance(first.value, str)):
                    problems.append(f"{where}: compile of non-literal text")
            if name in _PATH_LOADERS or (
                target.startswith("runpy.") and name in {"run_path", "run_module"}
            ):
                problems.append(f"{where}: {name} runs or imports code from a path")
            if target.startswith("site.") and name == "addsitedir":
                problems.append(f"{where}: site.addsitedir adds a code directory")
            if name == "import_module" and not in_engine:
                problems.append(f"{where}: import_module outside engine/")
            if (
                name in SUBPROCESS_FUNCS
                and target.split(".")[0] in {"subprocess", "os"}
                and string_tokens(node) & INSTALL_TOKENS
            ):
                problems.append(f"{where}: {target} with pip or install")
            for keyword in node.keywords:
                if (
                    keyword.arg == "trust_remote_code"
                    and isinstance(keyword.value, ast.Constant)
                    and keyword.value.value is True
                ):
                    problems.append(f"{where}: trust_remote_code=True")
    return problems


def write_module(root: Path, relative: str, source: str) -> None:
    path = root / relative
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(source, encoding="utf-8")


def test_no_gpl_graph_package__TIR_282(policy):
    lock = tomllib.loads((REPO / "uv.lock").read_text(encoding="utf-8"))
    locked = {licence_scan.normalize_name(p["name"]) for p in lock["package"]}
    for name in ("leidenalg", "python-igraph", "cdlib", "graph-tool"):
        assert name not in locked
        assert name in policy.deny


def test_no_word_vector_training__MST_143(tmp_path):
    assert python_files(SRC), "src/ holds no module, so the scan would pass for nothing"
    assert scan_word_vector_training(SRC) == []
    # the scan is not vacuous: each kind of violation is found
    write_module(tmp_path, "a.py", "import gensim.models\nfrom fasttext import train_supervised\n")
    write_module(tmp_path, "b.py", "m = Word2Vec(sentences)\nmodel.train(data)\nv.build_vocab(x)\n")
    write_module(tmp_path, "ok.py", "import json\nfrom pathlib import Path\nrun(train_split)\n")
    found = scan_word_vector_training(tmp_path)
    assert len(found) == 5, found
    assert not any(line.startswith("ok.py") for line in found)


def test_no_inprocess_llama__MOD_251(policy, tmp_path):
    lock = tomllib.loads((REPO / "uv.lock").read_text(encoding="utf-8"))
    locked = {licence_scan.normalize_name(p["name"]) for p in lock["package"]}
    assert "llama-cpp-python" not in locked
    assert "llama-cpp-python" in policy.deny
    assert python_files(SRC)
    assert scan_llama_imports(SRC) == []
    write_module(tmp_path, "a.py", "import llama_cpp\n")
    write_module(tmp_path, "b.py", "from llama_cpp import Llama\n")
    assert len(scan_llama_imports(tmp_path)) == 2


def test_runtime_never_installs_or_execs_fetched_code__SEC_305(tmp_path):
    assert python_files(SRC)
    assert scan_runtime_code_loading(SRC) == []

    violations = {
        "exec.py": "exec(source)\n",
        "eval.py": "value = eval(text)\n",
        "compile.py": "code = compile(text, 'x', 'exec')\n",
        "dunder.py": "mod = __import__(name)\n",
        "importlib.py": "import importlib\nmod = importlib.import_module(name)\n",
        "pip.py": "import subprocess\nsubprocess.run(['python', '-m', 'pip', 'install', 'x'])\n",
        "install.py": "import subprocess\nsubprocess.check_call(['uv', 'pip', 'install', 'x'])\n",
        "ossystem.py": "import os\nos.system('pip install x')\n",
        "remote.py": "load(path, trust_remote_code=True)\n",
        # R3-F13: other ways to run code from a path
        "runpy_path.py": "import runpy\nrunpy.run_path(home / 'plugin.py')\n",
        "runpy_module.py": "import runpy\nrunpy.run_module(name)\n",
        "spec.py": (
            "import importlib.util\n"
            "spec = importlib.util.spec_from_file_location('m', home / 'plugin.py')\n"
            "module = importlib.util.module_from_spec(spec)\n"
            "spec.loader.exec_module(module)\n"
        ),
        "loader.py": (
            "from importlib.machinery import SourceFileLoader\n"
            "SourceFileLoader('m', str(home)).load_module()\n"
        ),
        "syspath_insert.py": "import sys\nsys.path.insert(0, str(home))\nimport plugin\n",
        "syspath_append.py": "import sys\nsys.path.append(home)\n",
        # FT-F4: the variants of the same constructs
        "runpy_from.py": "from runpy import run_path\nrun_path(home / 'plugin.py')\n",
        "runpy_from_alias.py": "from runpy import run_module as rm\nrm(name)\n",
        "runpy_import_alias.py": "import runpy as r\nr.run_path(home)\n",
        "runpy_import_only.py": "import runpy\n",
        "importlib_alias.py": "import importlib as il\nmod = il.import_module(name)\n",
        "import_module_alias.py": ("from importlib import import_module as im\nmod = im(name)\n"),
        "import_module_from.py": "from importlib import import_module\nmod = import_module(n)\n",
        "loader_alias.py": (
            "from importlib.machinery import SourceFileLoader as L\n"
            "L('m', str(home)).load_module()\n"
        ),
        "spec_alias.py": (
            "from importlib.util import spec_from_file_location as sff\nsff('m', home)\n"
        ),
        "syspath_extend.py": "import sys\nsys.path.extend([str(home)])\n",
        "syspath_augassign.py": "import sys\nsys.path += [str(home)]\n",
        "syspath_slice.py": "import sys\nsys.path[0:0] = [str(home)]\n",
        "syspath_slice_all.py": "import sys\nsys.path[:] = [home, *sys.path]\n",
        "syspath_assign.py": "import sys\nsys.path = [str(home)] + sys.path\n",
        "syspath_alias.py": "import sys as s\ns.path.insert(0, home)\n",
        "syspath_from.py": "from sys import path\npath.append(home)\n",
        "addsitedir.py": "import site\nsite.addsitedir(home)\n",
        "addsitedir_from.py": "from site import addsitedir as add\nadd(home)\n",
        "builtins_exec.py": "import builtins\nbuiltins.exec(source)\n",
        "builtins_import.py": "import builtins\nbuiltins.__import__(name)\n",
        "subprocess_alias.py": ("import subprocess as sp\nsp.run(['uv', 'pip', 'install', 'x'])\n"),
        "subprocess_from.py": (
            "from subprocess import check_call\ncheck_call(['pip', 'install', 'x'])\n"
        ),
    }
    for filename, source in violations.items():
        write_module(tmp_path, filename, source)
    found = scan_runtime_code_loading(tmp_path)
    for filename in violations:
        assert any(line.startswith(filename + ":") for line in found), (filename, found)


def test_runtime_scan_allows_legitimate_code__SEC_305(tmp_path):
    write_module(tmp_path, "regex.py", "import re\nPATTERN = re.compile('x')\n")
    write_module(tmp_path, "literal.py", "code = compile('1 + 1', '<lit>', 'eval')\n")
    write_module(tmp_path, "sub.py", "import subprocess\nsubprocess.run(['git', 'pipeline'])\n")
    write_module(tmp_path, "safe.py", "load(path, trust_remote_code=False)\n")
    write_module(tmp_path, "syspath_literal.py", "import sys\nsys.path.insert(0, 'vendor')\n")
    write_module(
        tmp_path, "syspath_literals.py", "import sys\nsys.path += ['a']\nsys.path.extend(['b'])\n"
    )
    write_module(tmp_path, "read_path.py", "import sys\nfirst = sys.path[0]\nn = len(sys.path)\n")
    write_module(tmp_path, "re_alias.py", "import re as r\nx = r.compile('a')\nmodel.eval()\n")
    write_module(tmp_path, "sub_alias.py", "import subprocess as sp\nsp.run(['git', 'status'])\n")
    write_module(tmp_path, "other_run.py", "result = pool.run_path(x)\nobj.exec_module_x(1)\n")
    write_module(tmp_path, "engine/entry.py", "import importlib\nm = importlib.import_module(n)\n")
    assert scan_runtime_code_loading(tmp_path) == []
    # import_module is refused in any other package, including one named like engine
    write_module(tmp_path, "mcp/engine.py", "m = import_module(n)\n")
    assert len(scan_runtime_code_loading(tmp_path)) == 1


# --- review fixes: advisory audit, licence scan and register (R4-F4, F9 to F12) --------------

RUNTIME_LOCK = REPO / "plugin" / "runtime" / "uv.lock"


def _cvss_vuln(label: str | None, vector: str | None) -> dict:
    vuln: dict = {"id": "GHSA-x", "summary": "s"}
    if label:
        vuln["database_specific"] = {"severity": label}
    if vector:
        vuln["severity"] = [{"type": "CVSS_V3", "score": vector}]
    return vuln


def test_advisory_audit_covers_both_locks_without_the_local_wheel__SEC_304():
    # R4-F4: the runtime lock is what users install; the first-party wheel is not a PyPI release.
    both = advisory_audit.locked_packages([REPO / "uv.lock", RUNTIME_LOCK])
    root = advisory_audit.locked_packages([REPO / "uv.lock"])
    assert set(root) <= set(both)
    assert "retrellysrag" not in {name for name, _ in both}
    assert len(both) == len(set(both))
    runtime_only = advisory_audit.locked_packages([RUNTIME_LOCK])
    assert runtime_only and "retrellysrag" not in {name for name, _ in runtime_only}
    fetch = make_fetch({}, {})
    assert advisory_audit.main([], fetch=fetch) == 0
    queried = [
        q["package"]["name"] for url, payload in fetch.calls for q in payload.get("queries", [])
    ]
    assert sorted(queried) == sorted(name for name, _ in both)


def test_advisory_audit_refuses_a_reply_of_the_wrong_shape__SEC_304(capsys):
    # R4-F9: HTTP 200 with a body that pairs with no package must not read as "no advisories".
    packages = [("pyyaml", "5.3"), ("x", "1")]
    for body in ({}, {"results": []}, {"code": 3, "message": "bad"}):
        with pytest.raises(ValueError, match="results"):
            advisory_audit.audit(packages, lambda url, payload, body=body: body)
        code = advisory_audit.main([], fetch=lambda url, payload, body=body: body)
        assert code == 2, body
    assert "advisory audit" in capsys.readouterr().out


def test_advisory_audit_network_failure_exits_2__SEC_304(capsys):
    def down(url: str, payload: dict) -> dict:
        raise OSError("no route to host")

    assert advisory_audit.main([], fetch=down) == 2
    assert "could not reach" in capsys.readouterr().out


def test_advisory_severity_is_the_higher_of_label_and_score__SEC_304():
    critical_vector = "CVSS:3.1/AV:N/AC:L/PR:N/UI:N/S:U/C:H/I:H/A:H"  # 9.8
    assert advisory_audit._severity(_cvss_vuln("LOW", critical_vector))[0] == "CRITICAL"
    assert advisory_audit._severity(_cvss_vuln("CRITICAL", None)) == ("CRITICAL", None)
    assert advisory_audit._severity(_cvss_vuln("HIGH", critical_vector))[0] == "CRITICAL"
    assert advisory_audit._severity(_cvss_vuln("MODERATE", None)) == ("MODERATE", None)
    assert advisory_audit._severity(_cvss_vuln(None, None)) == ("UNKNOWN", None)


def test_licence_scan_reports_a_distribution_without_a_name__SEC_301(policy, monkeypatch):
    # R4-F11 (b): a distribution with no Name was skipped without a word; the same name twice
    # hid the second one.
    class FakeMetadata(dict):
        def get_all(self, key, default=None):
            return self.get(key, default)

    def dist(**fields):
        class FakeDist:
            version = "1.0"
            metadata = FakeMetadata(fields)

        return FakeDist()

    ok = {"Name": "foo", "License-Expression": "MIT"}
    bad_twin = {"Name": "foo", "License-Expression": "GPL-3.0-only"}
    monkeypatch.setattr(
        licence_scan.importlib.metadata,
        "distributions",
        lambda: [dist(**ok), dist(**bad_twin), dist(License="MIT")],
    )
    findings = licence_scan.scan_environment(policy)
    assert [f.ok for f in findings] == [False, False]
    assert {f.name for f in findings} == {"foo", "<no name 1>"}
    assert any("no Name" in f.reason for f in findings)


def test_licence_scan_locked_names_cover_both_locks__SEC_301():
    # R4-F4: the runtime lock's packages are named too; the local first-party wheel is not.
    names = licence_scan.locked_names(REPO / "uv.lock")
    assert names
    runtime = licence_scan.locked_names(RUNTIME_LOCK)
    assert runtime and "retrellysrag" not in runtime


def test_register_fails_on_an_unreviewed_release_history__SEC_302(tmp_path, capsys):
    # R4-F12: every entry's release history is read before the M1 plan (done 2026-11-29); from
    # then on `release_history_checked = false` is a problem, so a new dependency needs a review.
    register = tmp_path / "register.toml"
    register.write_text(
        (FIXTURES / "register_small.toml").read_text(encoding="utf-8")
        + '\n[foo]\nlicence = "MIT"\nmaintainer = "Example"\nrelease_history_checked = false\n'
        "runs_code_at_install = false\nsize_bytes = 1\nreviewed = 2026-11-20\n",
        encoding="utf-8",
    )
    code = register_check.main(
        ["--pyproject", str(FIXTURES / "pyproject_two_deps.toml"), "--register", str(register)]
    )
    out = capsys.readouterr().out
    assert "unreviewed release history: foo" in out
    assert code == 1


def test_register_holds_the_packages_sec_302_names__SEC_302(tmp_path, capsys):
    # R3-F7: SEC-302 names cryptography, keyring, tomlkit and lxml; each needs an entry, even
    # before it is a direct dependency (then `planned = true` and no size yet).
    registered = tomllib.loads(
        (REPO / "supply-chain" / "register.toml").read_text(encoding="utf-8")
    )
    for name in ("cryptography", "keyring", "tomlkit", "lxml"):
        assert name in registered, name
    register = tmp_path / "register.toml"
    register.write_text((FIXTURES / "register_small.toml").read_text(encoding="utf-8"))
    code = register_check.main(
        ["--pyproject", str(FIXTURES / "pyproject_two_deps.toml"), "--register", str(register)]
    )
    out = capsys.readouterr().out
    assert code == 1
    for name in ("cryptography", "keyring", "tomlkit", "lxml"):
        assert f"missing named entry: {name}" in out


def test_register_planned_entry_needs_no_size_until_it_is_a_dependency__SEC_302(tmp_path, capsys):
    named = "".join(
        f'\n[{n}]\nlicence = "MIT"\nmaintainer = "Example"\nrelease_history_checked = true\n'
        f"runs_code_at_install = false\nplanned = true\nreviewed = 2026-11-29\n"
        for n in ("cryptography", "keyring", "tomlkit", "lxml")
    )
    register = tmp_path / "register.toml"
    base = (FIXTURES / "register_small.toml").read_text(encoding="utf-8")
    foo = (
        '\n[foo]\nlicence = "MIT"\nmaintainer = "Example"\nrelease_history_checked = true\n'
        "runs_code_at_install = false\nsize_bytes = 1\nreviewed = 2026-11-20\n"
    )
    register.write_text(base + foo + named, encoding="utf-8")
    args = ["--pyproject", str(FIXTURES / "pyproject_two_deps.toml"), "--register", str(register)]
    assert register_check.main(args) == 0, capsys.readouterr().out
    capsys.readouterr()
    # A planned entry for a package that is now a direct dependency is a problem.
    register.write_text(base + foo.replace("size_bytes = 1\n", "planned = true\n") + named)
    assert register_check.main(args) == 1
    assert "foo: planned entry for a direct dependency" in capsys.readouterr().out


# --- the parser packages (ING-121, SEC-301, D-108, D-115, D-116) -------------------------------

# Every package Task 5 adds that every CI system installs (direct, grammar wheel, transitive).
DIRECT_PARSER_PACKAGES = (
    "pypdfium2", "pypdf", "python-docx", "python-pptx", "openpyxl", "beautifulsoup4", "lxml",
    "markdown-it-py", "python-frontmatter", "striprtf", "python-oxmsg", "nbformat",
    "ruamel.yaml", "tree-sitter", "charset-normalizer", "puremagic", "py3langid", "dateparser",
    "tokenizers",
)  # fmt: skip
GRAMMAR_PACKAGES = (
    "tree-sitter-python", "tree-sitter-javascript", "tree-sitter-typescript", "tree-sitter-java",
    "tree-sitter-c", "tree-sitter-cpp", "tree-sitter-c-sharp", "tree-sitter-go",
    "tree-sitter-rust", "tree-sitter-ruby", "tree-sitter-php", "tree-sitter-bash",
    "tree-sitter-sql", "tree-sitter-kotlin",
)  # fmt: skip
TRANSITIVE_PARSER_PACKAGES = (
    "pillow", "xlsxwriter", "et-xmlfile", "soupsieve", "mdurl", "pyyaml", "olefile",
    "fastjsonschema", "jupyter-core", "traitlets", "platformdirs", "regex", "python-dateutil",
    "pytz", "tzlocal", "tzdata", "huggingface-hub", "fsspec", "tqdm",
)  # fmt: skip


def test_parser_packages_pass_licence_scan__ING_121(environment_findings):
    findings = {licence_scan.normalize_name(f.name): f for f in environment_findings}
    expected = [
        licence_scan.normalize_name(n)
        for n in (*DIRECT_PARSER_PACKAGES, *GRAMMAR_PACKAGES, *TRANSITIVE_PARSER_PACKAGES)
    ]
    assert len(expected) == len(set(expected)) == 19 + 14 + 19
    assert [n for n in expected if n not in findings] == [], "installed and scanned"
    assert [(n, findings[n].reason) for n in expected if not findings[n].ok] == []
    assert [f.name for f in environment_findings if not f.ok] == []


def test_parser_dependencies_are_declared_with_their_floors__ING_121():
    pyproject = tomllib.loads((REPO / "pyproject.toml").read_text(encoding="utf-8"))
    declared = {
        licence_scan.normalize_name(re.split(r"[<>=!~ ;\[]", r, maxsplit=1)[0]): r.replace(" ", "")
        for r in pyproject["project"]["dependencies"]
    }
    for name in (*DIRECT_PARSER_PACKAGES, *GRAMMAR_PACKAGES):
        assert licence_scan.normalize_name(name) in declared, name
    # lxml 6.2.1 carries the fixes of the 6.2.0 advisories; py3langid 0.4.0 is the first
    # release that loads its model without pickle (Task 2's report, sections 6 and 8).
    assert declared["lxml"].startswith("lxml>=6.2.1")
    assert declared["py3langid"] == "py3langid>=0.4.0,<0.5"
    # the locks hold at least those releases
    for lock_path in (REPO / "uv.lock", RUNTIME_LOCK):
        lock = tomllib.loads(lock_path.read_text(encoding="utf-8"))
        versions = {p["name"]: p["version"] for p in lock["package"]}
        assert tuple(int(x) for x in versions["lxml"].split(".")) >= (6, 2, 1), lock_path.name
        assert versions["py3langid"].startswith("0.4."), lock_path.name


def test_no_unlisted_licence_in_locked_parser_packages__ING_122():
    # ING-122: a package the deny list names is not in either lock (pathspec is the trap: a
    # parser library may bring it in).
    for lock_path in (REPO / "uv.lock", RUNTIME_LOCK):
        lock = tomllib.loads(lock_path.read_text(encoding="utf-8"))
        locked = {licence_scan.normalize_name(p["name"]) for p in lock["package"]}
        assert locked.isdisjoint(licence_scan.load_policy().deny), lock_path.name


def test_planted_pathspec_in_a_lock_fails_the_scan__ING_122(tmp_path):
    lock_text = (
        'version = 1\n\n[[package]]\nname = "pathspec"\nversion = "1.0.0"\n'
        'source = { registry = "https://pypi.org/simple" }\n'
    )
    lock = tomllib.loads(lock_text)
    policy = licence_scan.load_policy()
    problems = lock_checks.check_denied(lock, sorted(policy.deny))
    assert any(p.startswith("pathspec: on the deny list") for p in problems), problems
    assert (
        lock_checks.check_denied({"package": [{"name": "dateparser"}]}, sorted(policy.deny)) == []
    )
    # the licence scan refuses the name whatever licence it declares
    assert licence_scan.evaluate("MIT", [], "pathspec", policy).ok is False


# --- the reviewed licence override (D-116) ---------------------------------------------------

PYPDFIUM2_TEXT = "BSD-3-Clause, Apache-2.0, dependency licenses"


def _override_policy(policy, **overrides):
    return dataclasses.replace(
        policy,
        overrides={
            licence_scan.normalize_name(n): licence_scan.Override(
                version=v, licence=lic, reason="planted", reviewed=datetime.date(2026, 12, 12)
            )
            for n, (v, lic) in overrides.items()
        },
    )


def test_licence_override_applies_only_to_its_package_and_version__SEC_301(policy):
    entry = policy.overrides["pypdfium2"]
    assert entry.licence == "BSD-3-Clause OR Apache-2.0"
    # the version the override names is the locked one (both locks)
    for lock_path in (REPO / "uv.lock", RUNTIME_LOCK):
        lock = tomllib.loads(lock_path.read_text(encoding="utf-8"))
        locked = {p["name"]: p["version"] for p in lock["package"]}
        assert locked["pypdfium2"] == entry.version, lock_path.name

    def verdict(name, version, pol=policy, text=PYPDFIUM2_TEXT):
        return licence_scan.evaluate(None, [], name, pol, licence_text=text, version=version)

    # at the named version the override makes pypdfium2 pass, and the reason says why
    ok = verdict("pypdfium2", entry.version)
    assert ok.ok and "override" in ok.reason, ok.reason
    assert verdict("PyPDFium2", entry.version).ok  # names compare after normalisation
    # without the override the same metadata is unknown (the guard's counterpart)
    bare = dataclasses.replace(policy, overrides={})
    assert not verdict("pypdfium2", entry.version, bare).ok
    # another version fails as unknown, naming both versions
    other = verdict("pypdfium2", "99.0.0")
    assert not other.ok and "unknown" in other.reason and entry.version in other.reason
    assert not verdict("pypdfium2", None).ok  # no version read: no override
    # another package with the same metadata and no override fails as unknown
    assert "unknown" in verdict("some-other-package", entry.version).reason
    assert not verdict("some-other-package", entry.version).ok
    # an override whose expression is outside `allow` fails, at its own version
    bad = _override_policy(policy, planted=("1.0", "GPL-3.0-only"))
    refused = verdict("planted", "1.0", bad)
    assert not refused.ok and "GPL-3.0-only" in refused.reason
    mixed = _override_policy(policy, planted=("1.0", "MIT AND LicenseRef-Unknown"))
    assert not verdict("planted", "1.0", mixed).ok
    # a real expression is not replaced by an override
    gpl = licence_scan.evaluate(
        "GPL-3.0-only",
        [],
        "planted",
        _override_policy(policy, planted=("1.0", "MIT")),
        version="1.0",
    )
    assert not gpl.ok
    # the deny list wins over an override
    denied = _override_policy(policy, pathspec=("1.0", "MIT"))
    assert "denied" in verdict("pathspec", "1.0", denied).reason


def test_licence_override_reaches_the_environment_scan__SEC_301(policy, monkeypatch):
    entry = policy.overrides["pypdfium2"]

    class FakeMetadata(dict):
        def get_all(self, key, default=None):
            return self.get(key, default)

    def dist(version):
        class FakeDist:
            metadata = FakeMetadata({"Name": "pypdfium2", "License": PYPDFIUM2_TEXT})

        FakeDist.version = version
        return FakeDist()

    for version, expected in ((entry.version, True), ("99.0.0", False)):
        monkeypatch.setattr(
            licence_scan.importlib.metadata, "distributions", lambda v=version: [dist(v)]
        )
        findings = licence_scan.scan_environment(policy)
        assert [f.ok for f in findings] == [expected], version


def test_incomplete_licence_override_is_a_policy_error__SEC_301(tmp_path):
    base = (REPO / "supply-chain" / "policy.toml").read_text(encoding="utf-8")
    raw = tomllib.loads(base)
    assert list(raw["licence_override"]) == ["pypdfium2"]
    for field in ("version", "licence", "reason", "reviewed"):
        entry = dict(raw["licence_override"]["pypdfium2"])
        del entry[field]
        text = base.split("[licence_override.pypdfium2]")[0] + "[licence_override.pypdfium2]\n"
        text += "".join(f'{k} = "{v}"\n' for k, v in entry.items() if k != "reviewed")
        text += f"reviewed = {entry['reviewed']}\n" if "reviewed" in entry else ""
        path = tmp_path / f"policy-{field}.toml"
        path.write_text(text, encoding="utf-8")
        with pytest.raises(licence_scan.PolicyError, match=field):
            licence_scan.load_policy(path)


def test_incomplete_mpl_bundled_entry_is_a_policy_error__SEC_301(tmp_path):
    base = (REPO / "supply-chain" / "policy.toml").read_text(encoding="utf-8")
    raw = tomllib.loads(base)
    assert list(raw["mpl_bundled"]) == ["colored", "option-ext"]
    for field in ("wheel", "licence", "condition"):
        entry = {k: v for k, v in raw["mpl_bundled"]["colored"].items() if k != field}
        text = base.split("[mpl_bundled.colored]")[0] + "[mpl_bundled.colored]\n"
        text += "".join(f'{k} = "{v}"\n' for k, v in entry.items())
        path = tmp_path / f"policy-{field}.toml"
        path.write_text(text, encoding="utf-8")
        with pytest.raises(licence_scan.PolicyError, match=field):
            licence_scan.load_policy(path)


def test_a_bundled_crate_name_does_not_approve_a_python_package__SEC_301(policy):
    # `colored` is also a PyPI package: the crate entry must not let an MPL-2.0 package of
    # that name through the scan, which reads only the list of packages (D-045)
    for name in ("colored", "option-ext"):
        verdict = licence_scan.evaluate("MPL-2.0", [], name, policy)
        assert not verdict.ok and "owner-approved" in verdict.reason, name
    assert licence_scan.evaluate("MPL-2.0", [], "certifi", policy).ok


# --- bundled components in the register and NOTICE (D-107, D-108, D-115, D-116) ----------------

# The lists of Task 2's report, section 10, read again against the wheels (Task 5's report).
# `components` are list items of the entry (matched whole, outside parentheses, so a name
# inside another component's licence list does not count); `terms` are matched whole anywhere.
BUNDLED_COMPONENTS = {
    "lxml": ["libiconv", "libxml2", "libxslt", "zlib"],
    "regex": [],
    "pypdfium2": [
        "PDFium", "abseil", "highway", "FreeType", "libjpeg-turbo", "libpng", "libtiff", "ICU",
        "Anti-Grain Geometry", "HarfBuzz", "lcms", "OpenJPEG", "dragonbox", "fast_float",
        "simdutf", "zlib", "brotli", "libyuv", "llvm-libc",
        # D-116: the build's own licence files
        "musl", "pdfium-binaries",
        # D-117: the GCC runtime of the musllinux wheels, with the platforms that carry it
        "libgcc_s", "libstdc++", "musllinux",
    ],
    "pillow": [
        "FreeType", "libjpeg-turbo", "libpng", "libtiff", "HarfBuzz", "liblzma", "zstd",
        "libavif", "AOM", "Raqm", "bzip2", "Tcl/Tk", "dav1d", "libwebp", "libyuv", "Brotli",
        "lcms2", "OpenJPEG", "libxcb", "libXau", "libXdmcp", "zlib-ng",
    ],
    # D-119: the MPL-2.0 crates bundled in the wheels; D-120: the ICU4X crates (Unicode-3.0)
    "hf-xet": [
        "colored", "option-ext",
        "icu_collections", "icu_locale_core", "icu_normalizer", "icu_normalizer_data",
        "icu_properties", "icu_properties_data", "icu_provider", "litemap", "potential_utf",
        "tinystr", "writeable", "yoke", "yoke-derive", "zerofrom", "zerofrom-derive", "zerotrie",
        "zerovec", "zerovec-derive",
    ],
    # D-120: the ICU4X crates of pydantic-core's SBOM
    "pydantic-core": [
        "icu_collections", "icu_locid", "icu_locid_transform", "icu_locid_transform_data",
        "icu_normalizer", "icu_normalizer_data", "icu_properties", "icu_properties_data",
        "icu_provider", "icu_provider_macros", "litemap", "tinystr", "writeable", "yoke",
        "yoke-derive", "zerofrom", "zerofrom-derive", "zerovec", "zerovec-derive",
    ],
    # D-121: the ICU-derived UTF headers compiled into the tree-sitter runtime
    "tree-sitter": ["ICU", "ptypes.h", "umachine.h", "urename.h", "utf.h", "utf8.h", "utf16.h"],
    # D-122: pywin32's adodbapi (LGPL-2.1) and scintilla.dll (the Scintilla licence)
    "pywin32": ["adodbapi", "scintilla.dll"],
}  # fmt: skip
BUNDLED_TERMS = {
    "lxml": ["LGPL-2.1", "D-108"],
    "regex": ["CNRI-Python", "Apache-2.0", "Python 1.6", "D-115"],
    "pypdfium2": ["GCC-exception-3.1", "D-116", "D-117"],
    "pillow": ["D-116"],
    "hf-xet": ["MPL-2.0", "D-119", "Unicode-3.0", "D-120"],
    "pydantic-core": ["Unicode-3.0", "D-120"],
    "tree-sitter": ["Unicode-DFS-2016", "D-121"],
    "pywin32": ["LGPL-2.1", "Scintilla licence", "source offer", "D-122"],
}


def _register_text(name: str) -> str:
    register = tomllib.loads((REPO / "supply-chain" / "register.toml").read_text(encoding="utf-8"))
    entries = {licence_scan.normalize_name(k): v for k, v in register.items()}
    entry = entries[name]
    return " ".join(str(v) for v in entry.values())


def _notice_text(name: str) -> str:
    """The bullet of NOTICE's third-party list that starts with the package name."""
    notice = (REPO / "NOTICE").read_text(encoding="utf-8")
    bullets = re.split(r"\n(?=- )", notice.split("Third-party components of dependencies", 1)[1])
    for bullet in bullets:
        if bullet.lower().startswith(f"- {name}"):
            return " ".join(bullet.split())
    return ""


def _mask(text: str) -> str:
    """The text with everything inside parentheses blanked (same length)."""
    out, depth = [], 0
    for char in text:
        if char == "(":
            depth += 1
        out.append(" " if depth else char)
        if char == ")" and depth:
            depth -= 1
    return "".join(out)


def _name_spans(text: str, name: str) -> list[tuple[int, int]]:
    pattern = rf"(?<![A-Za-z0-9_-]){re.escape(name)}(?![A-Za-z0-9_-])"
    return [m.span() for m in re.finditer(pattern, text, re.I)]


def _missing(text: str, components: list[str], terms: list[str] = ()) -> list[str]:
    """Components absent as whole list items (outside parentheses) and terms absent as whole
    words anywhere in the text."""
    folded = " ".join(text.split())
    masked = _mask(folded)
    gone = [c for c in components if not _name_spans(masked, c)]
    return gone + [t for t in terms if not _name_spans(folded, t)]


def _drop_item(text: str, component: str) -> str:
    """The text with each list-item occurrence of the component removed."""
    folded = " ".join(text.split())
    for start, end in reversed(_name_spans(_mask(folded), component)):
        folded = folded[:start] + folded[end:]
    return folded


def test_bundled_components_in_register_and_notice__SEC_301():
    for package, components in BUNDLED_COMPONENTS.items():
        terms = BUNDLED_TERMS[package]
        register_text, notice_text = _register_text(package), _notice_text(package)
        assert notice_text, f"NOTICE has no entry for {package}"
        assert _missing(register_text, components, terms) == [], f"register entry of {package}"
        assert _missing(notice_text, components, terms) == [], f"NOTICE entry of {package}"
        # removing one item of the real text fails the real check, in the register and in NOTICE
        for component in components:
            for text in (register_text, notice_text):
                assert component in _missing(_drop_item(text, component), components), (
                    package,
                    component,
                )
    # the two removals U2-F3 found passing, made on the real register text: the PDFium item
    # (still a substring of pypdfium2) and the zlib item (still named in libjpeg-turbo's licences)
    register_text = _register_text("pypdfium2")
    for item in ("PDFium (BSD-3-Clause), ", "simdutf (MIT), zlib, brotli"):
        assert item in register_text, item
    no_pdfium = register_text.replace("PDFium (BSD-3-Clause), ", "")
    assert "PDFium" in _missing(no_pdfium, BUNDLED_COMPONENTS["pypdfium2"])
    no_zlib = register_text.replace("simdutf (MIT), zlib, brotli", "simdutf (MIT), brotli")
    assert "zlib" in _missing(no_zlib, BUNDLED_COMPONENTS["pypdfium2"])
    # D-120: a crate whose name is the start of another's (yoke, yoke-derive) is not satisfied by
    # that other crate when its own item is removed from the real text
    for package, item in (
        ("hf-xet", "writeable, yoke, yoke-derive"),
        ("pydantic-core", "writeable, yoke, yoke-derive"),
    ):
        for text in (_register_text(package), _notice_text(package)):
            folded = " ".join(text.split())
            assert item in folded, (package, item)
            edited = folded.replace(item, "writeable, yoke-derive")
            assert _missing(edited, BUNDLED_COMPONENTS[package]) == ["yoke"], (package, text[:20])
    # whole names: a longer word that holds the name does not satisfy it
    assert _missing("pypdfium2 and libzlib-ng", ["PDFium", "zlib"]) == ["PDFium", "zlib"]
    assert _missing("zlib-ng (zlib), musllinux_1_2", ["zlib", "musllinux"]) == ["zlib", "musllinux"]
    # D-117 names the runtime with the platforms that bundle it, in one sentence of each text;
    # a bare mention (the manylinux wheels link the system libgcc_s) does not count
    for text in (_register_text("pypdfium2"), _notice_text("pypdfium2")):
        folded = " ".join(text.split())
        assert re.search(r"musllinux.{0,150}bundle.{0,100}libgcc_s.{0,30}libstdc\+\+", folded)
        # U2-F5: which wheels were read for the GCC runtime, and that the others were not
        assert re.search(r"wheels read for[^.]{0,300}x86_64 and aarch64", folded, re.I)
        assert re.search(r"not read[^.]{0,200}(i686|armv7l|ppc64le|s390x|riscv64)", folded, re.I)
    notice = (REPO / "NOTICE").read_text(encoding="utf-8")
    assert "numpy" in notice  # D-107 stays


# --- every licence in the wheels' own SBOMs (SEC-301, D-119 to D-123) -------------------------

# Licences SEC-301 accepts for a component bundled inside a wheel beyond the allow-list; such a
# component is named in its wheel's register entry and NOTICE (D-120, D-121; D-122's Scintilla
# licence has no SPDX identifier and `pywin32` carries no SBOM, see the pywin32 test).
NAMED_LICENCES = (
    "Unicode-3.0", "Unicode-DFS-2016", "BSL-1.0", "Unlicense", "Apache-2.0 WITH LLVM-exception",
)  # fmt: skip
# Components an owner decision accepts under a licence outside both lists, by wheel and
# component (any `a / b` alternative of the SBOM's name): the licences accepted. Each is named.
DECIDED_COMPONENTS = {
    ("pillow", "FreeType"): {"FTL"},  # D-116
    ("pillow", "libjpeg-turbo"): {"IJG"},  # D-116
    ("pillow", "libtiff"): {"libtiff"},  # D-116
    ("pillow", "libxcb"): {"X11"},  # D-116
    ("pillow", "libXau"): {"X11"},  # D-116; Linux wheels, auditwheel's SBOM
}
# Components whose SBOM entry gives no licence, read from the component's own licence text, at
# the version read (a new version fails until it is read again).
READ_LICENCES = {
    # cryptography's sbom.json; OpenSSL's LICENSE.txt at tag openssl-4.0.3 (register entry)
    ("cryptography", "openssl", "4.0.3"): "Apache-2.0",
    # auditwheel's SBOM of the Linux wheels (an AlmaLinux 8 package); Pillow's LICENSE, XAU
    ("pillow", "libXau", "1.0.9-3.el8"): "X11",
}
# Components an SBOM lists that the wheel does not hold: the file-name fragment that would show
# them. Pillow's SBOM lists its optional libraries; these two are in no wheel (register entry).
NOT_IN_WHEEL = {("pillow", "FriBiDi"): "fribidi", ("pillow", "libimagequant"): "imagequant"}
# Crates that are build-time only while the SBOM's graph reaches them from its root only through
# the proc-macro toolchain (a proc-macro crate runs in the compiler and is not linked).
BUILD_TIME_CRATES = {"unicode-ident"}
PROC_MACRO_TOOLCHAIN = {"proc-macro2", "syn", "quote"}
# Every runtime wheel built from Rust; each carries an SBOM (a maturin build writes one).
RUST_WHEELS = {"hf-xet", "pydantic-core", "tokenizers", "cryptography", "rpds-py"}

_RANK = {"allow": 0, "name": 1, "fail": 2}


def _sbom_documents(dist) -> list[dict]:
    """The CycloneDX SBOMs a wheel carries in `*.dist-info/sboms/`."""
    documents = []
    for file in dist.files or []:
        parts = Path(str(file).replace("\\", "/")).parts
        if "sboms" in parts and parts[-1].endswith(".json"):
            documents.append(json.loads(dist.locate_file(file).read_text(encoding="utf-8")))
    return documents


def _sbom_components(dist) -> list[dict]:
    return [c for document in _sbom_documents(dist) for c in document.get("components", [])]


def _alternatives(name: str) -> list[str]:
    return [part.strip() for part in name.split(" / ") if part.strip()]


def _component_expression(wheel: str, component: dict) -> tuple[str | None, str]:
    """The SPDX expression of a component's licences (several are read as AND), or None and
    the reason it has none."""
    parts = []
    for entry in component.get("licenses", []):
        if entry.get("expression"):
            parts.append(entry["expression"])
        elif entry.get("license", {}).get("id"):
            parts.append(entry["license"]["id"])
        else:
            return None, f"a licence without an SPDX identifier ({entry.get('license')})"
    if parts:
        return " AND ".join(f"({p})" for p in parts), ""
    for alternative in _alternatives(component.get("name", "")):
        read = READ_LICENCES.get((wheel, alternative, component.get("version")))
        if read:
            return read, ""
    return None, "no licence"


def _licence_verdict(tree: tuple, accepted: dict[str, str]) -> tuple[str, set[str]]:
    """`allow`, `name` (accepted, to be named, with the identifiers that make it so) or
    `fail` for one expression; `accepted` maps a lower-cased identifier to its outcome."""
    if tree[0] == "id":
        outcome = accepted.get(tree[1].lower(), "fail")
        return outcome, ({tree[1]} if outcome != "allow" else set())
    results = [_licence_verdict(part, accepted) for part in tree[1]]
    pick = min if tree[0] == "or" else max
    outcome = pick((r[0] for r in results), key=_RANK.get)
    return outcome, {i for r in results if r[0] == outcome for i in r[1]}


def _build_time_refs(document: dict) -> set[str]:
    """bom-refs the SBOM's graph does not reach from its root once the proc-macro toolchain and
    every crate that depends on it are cut. With no graph or root, nothing is build-time."""
    root = document.get("metadata", {}).get("component", {}).get("bom-ref")
    graph = {e["ref"]: e.get("dependsOn", []) for e in document.get("dependencies", [])}
    names = {c.get("bom-ref"): c.get("name") for c in document.get("components", [])}
    if root is None or root not in graph:
        return set()
    toolchain = {r for r, n in names.items() if n in PROC_MACRO_TOOLCHAIN}
    cut = toolchain | {r for r, deps in graph.items() if toolchain.intersection(deps)}
    seen, stack = {root}, [root]
    while stack:
        for ref in graph.get(stack.pop(), []):
            if ref not in seen and ref not in cut:
                seen.add(ref)
                stack.append(ref)
    return set(names) - seen


def _is_root(component: dict, root: dict) -> bool:
    """Whether a listed component is the SBOM's own root (`metadata.component`): the same
    bom-ref or the same purl. A component that only has the root's name is not the root."""
    return any(root.get(key) and component.get(key) == root[key] for key in ("bom-ref", "purl"))


def bundled_licence_problems(
    sboms: dict[str, list[dict]],
    register_text,
    notice_text,
    mpl_bundled,
    allow,
    wheel_files: dict[str, list[str]] | None = None,
) -> list[str]:
    """Every component of each wheel's SBOMs against SEC-301 (D-119 to D-123): a licence on the
    allow-list passes; one of NAMED_LICENCES, an MPL-2.0 crate in `mpl_bundled` for that wheel
    or a licence an owner decision accepted for that component passes when the component is
    named (whole name) in the wheel's register entry and NOTICE bullet; anything else fails, as
    does a component with no licence. `OR` passes on its best side, `AND` takes its worst part,
    `WITH` is one identifier. Not named (licence still checked): `scope: excluded` components
    and BUILD_TIME_CRATES the graph shows build-time only. Not checked: NOT_IN_WHEEL entries,
    while the wheel's files show no such library. Limits: the SBOMs of the wheels installed on
    the system that runs the test (CI runs Windows, macOS and Linux); a wheel without an SBOM
    is read by hand (register entries; the pywin32 and grammar tests)."""
    problems = []
    base = {a.lower(): "allow" for a in allow}
    base.update({n.lower(): "name" for n in NAMED_LICENCES})
    for wheel, documents in sboms.items():
        for document in documents:
            build_time = _build_time_refs(document)
            root = document.get("metadata", {}).get("component", {})
            for component in document.get("components", []):
                name = component.get("name", "")
                if _is_root(component, root):
                    continue  # the wheel itself (auditwheel's SBOM); the licence scan reads it
                where = f"{wheel}: {name} {component.get('version')}"
                absent = [NOT_IN_WHEEL.get((wheel, a)) for a in _alternatives(name)]
                if fragment := next((f for f in absent if f), None):
                    files = (wheel_files or {}).get(wheel, [])
                    shown = [f for f in files if fragment in f.lower()]
                    if shown:
                        problems.append(f"{where}: listed as not in the wheel, but {shown}")
                    continue
                accepted = dict(base)
                for alternative in _alternatives(name):
                    for licence in DECIDED_COMPONENTS.get((wheel, alternative), ()):
                        accepted[licence.lower()] = "name"
                entry = mpl_bundled.get(licence_scan.normalize_name(name))
                if entry is not None and entry.wheel == wheel:
                    accepted["mpl-2.0"] = "name"
                expression, reason = _component_expression(wheel, component)
                if expression is None:
                    problems.append(f"{where}: {reason}")
                    continue
                try:
                    tree = licence_scan.parse_expression(expression)
                except ValueError as error:
                    problems.append(f"{where}: unparsable licence {expression!r} ({error})")
                    continue
                outcome, ids = _licence_verdict(tree, accepted)
                if outcome == "fail":
                    problems.append(f"{where}: licence {expression} is not accepted")
                    continue
                if outcome == "allow" or component.get("scope") == "excluded":
                    continue
                if name in BUILD_TIME_CRATES and component.get("bom-ref") in build_time:
                    continue
                terms = sorted(i for i in ids if i.lower() in {n.lower() for n in NAMED_LICENCES})
                terms += ["MPL-2.0"] if any(i.lower() == "mpl-2.0" for i in ids) else []
                for label, text in (
                    ("register", register_text(wheel)),
                    ("NOTICE", notice_text(wheel)),
                ):
                    named = any(not _missing(text, [a]) for a in _alternatives(name))
                    if not named or _missing(text, [], terms):
                        problems.append(f"{where} ({expression}) is not named in its {label} text")
    return problems


def _installed_runtime_wheels():
    import importlib.metadata

    runtime = set(licence_scan.locked_names(RUNTIME_LOCK))
    wheels = {}
    for dist in importlib.metadata.distributions():
        name = licence_scan.normalize_name(dist.metadata["Name"])
        if name in runtime:
            wheels[name] = dist
    return wheels


def _register_text_or_empty(name: str) -> str:
    try:
        return _register_text(name)
    except KeyError:
        return ""


def test_wheel_sbom_components_are_named_in_register_and_notice__SEC_301():
    policy = licence_scan.load_policy()
    wheels = _installed_runtime_wheels()
    sboms = {n: docs for n, d in wheels.items() if (docs := _sbom_documents(d))}
    files = {n: [str(f).replace("\\", "/") for f in d.files or []] for n, d in wheels.items()}
    # the wheels of D-119 and D-120 carry SBOMs here (a Rust wheel built by maturin does)
    assert {"hf-xet", "pydantic-core"} <= set(sboms), sorted(sboms)
    assert (
        bundled_licence_problems(
            sboms, _register_text_or_empty, _notice_text, policy.mpl_bundled, policy.allow, files
        )
        == []
    )
    # D-120 to D-122's licences are the ones SEC-301 lists
    sec_301 = (REPO / "docs" / "specs" / "15-security-and-privacy.md").read_text(encoding="utf-8")
    sec_301 = next(line for line in sec_301.splitlines() if line.startswith("| SEC-301 |"))
    for licence in NAMED_LICENCES:
        assert licence in sec_301, licence
    assert "Scintilla licence" in sec_301


def _crate(name: str, licence: str | None, **extra) -> dict:
    component = {"name": name, "version": "1.0.0", "bom-ref": f"ref:{name}", **extra}
    if licence is not None:
        component["licenses"] = [{"expression": licence}]
    return component


def _named_text(*names: str):
    """A register and NOTICE text that names these components with every accepted licence."""
    text = ", ".join(names) + " (" + ", ".join(NAMED_LICENCES) + ", MPL-2.0)"
    return lambda wheel: text


# Each case: (component, the names the register and NOTICE give, expected to fail). The planted
# wheel is `hf-xet`, so `colored` is in `mpl_bundled` for it.
BUNDLED_LICENCE_CASES = {
    "gpl": (_crate("planted", "GPL-3.0-only"), ["planted"], True),
    "lgpl": (_crate("planted", "LGPL-2.1-or-later"), ["planted"], True),
    "wtfpl": (_crate("planted", "WTFPL"), ["planted"], True),
    "no-licence": (_crate("planted", None), ["planted"], True),
    "licence-name-only": (
        {"name": "planted", "version": "1", "licenses": [{"license": {"name": "Custom"}}]},
        ["planted"],
        True,
    ),
    "mit-and-gpl": (_crate("planted", "MIT AND GPL-2.0-only"), ["planted"], True),
    "gpl-or-lgpl": (_crate("planted", "GPL-2.0-only OR LGPL-2.1-only"), ["planted"], True),
    "gpl-with-exception": (
        _crate("planted", "GPL-2.0-only WITH Classpath-exception-2.0"),
        ["planted"],
        True,
    ),
    "apache-with-other-exception": (
        _crate("planted", "Apache-2.0 WITH Swift-exception"),
        ["planted"],
        True,
    ),
    "unparsable": (_crate("planted", "MIT AND"), ["planted"], True),
    "several-entries-one-gpl": (
        {
            "name": "planted",
            "version": "1",
            "licenses": [{"license": {"id": "MIT"}}, {"license": {"id": "GPL-3.0-only"}}],
        },
        ["planted"],
        True,
    ),
    "mpl-not-in-mpl-bundled": (_crate("planted", "MPL-2.0"), ["planted"], True),
    "excluded-scope-gpl": (_crate("planted", "GPL-3.0-only", scope="excluded"), [], True),
    "decided-licence-elsewhere": (_crate("FreeType", "FTL"), ["FreeType"], True),
    # D-120 and D-121 licences: named passes, unnamed fails
    **{
        f"{licence}-unnamed": (_crate("planted", licence), ["other"], True)
        for licence in NAMED_LICENCES
    },
    **{
        f"{licence}-named": (_crate("planted", licence), ["planted"], False)
        for licence in NAMED_LICENCES
    },
    "unicode-and-mit-unnamed": (_crate("planted", "MIT AND Unicode-3.0"), ["other"], True),
    "prefix-of-a-named-crate": (_crate("yoke", "Unicode-3.0"), ["yoke-derive"], True),
    "allowed-side-of-or": (_crate("planted", "Unlicense OR MIT"), [], False),
    "bsl-or-mit": (_crate("planted", "Apache-2.0 OR BSL-1.0 OR MIT"), [], False),
    "allow-list-crate": (_crate("planted", "MIT OR Apache-2.0"), [], False),
    "mpl-in-mpl-bundled-named": (_crate("colored", "MPL-2.0"), ["colored"], False),
    "mpl-in-mpl-bundled-unnamed": (_crate("colored", "MPL-2.0"), ["other"], True),
    "excluded-scope-llvm": (
        _crate("planted", "Apache-2.0 WITH LLVM-exception", scope="excluded"),
        [],
        False,
    ),
}


@pytest.mark.parametrize("case", sorted(BUNDLED_LICENCE_CASES))
def test_bundled_licence_cases__SEC_301(case):
    policy = licence_scan.load_policy()
    component, named, fails = BUNDLED_LICENCE_CASES[case]
    text = _named_text(*named) if named else (lambda wheel: "")
    problems = bundled_licence_problems(
        {"hf-xet": [{"components": [component]}]}, text, text, policy.mpl_bundled, policy.allow
    )
    assert bool(problems) is fails, problems


def test_bundled_licence_graph_and_decisions__SEC_301():
    policy = licence_scan.load_policy()

    def run(wheel, document, text=lambda w: "", files=None):
        return bundled_licence_problems(
            {wheel: [document]}, text, text, policy.mpl_bundled, policy.allow, files
        )

    def graph(edges):
        return [{"ref": f"ref:{a}", "dependsOn": [f"ref:{b}" for b in bs]} for a, bs in edges]

    ident = _crate("unicode-ident", "(MIT OR Apache-2.0) AND Unicode-3.0")
    toolchain = [_crate(n, "MIT OR Apache-2.0") for n in ("proc-macro2", "syn", "my-derive")]
    build_only = {
        "metadata": {"component": {"bom-ref": "ref:root"}},
        "components": [ident, *toolchain, _crate("runtime", "MIT")],
        "dependencies": graph(
            [
                ("root", ["runtime", "my-derive"]),
                ("my-derive", ["syn", "proc-macro2"]),
                ("syn", ["proc-macro2", "unicode-ident"]),
                ("proc-macro2", ["unicode-ident"]),
            ]
        ),
    }
    # reached only through the proc-macro toolchain: build-time, not named
    assert run("tokenizers", build_only) == []
    # a runtime crate depends on it: it is linked, so it is named
    linked = json.loads(json.dumps(build_only))
    linked["dependencies"][0]["dependsOn"].append("ref:unicode-ident")
    assert run("tokenizers", linked)
    # no graph: nothing is build-time
    assert run("tokenizers", {"components": [ident]})
    # a build-time crate is not a pass for a licence that is not accepted
    gpl_ident = json.loads(json.dumps(build_only))
    gpl_ident["components"][0]["licenses"] = [{"expression": "GPL-3.0-only"}]
    assert run("tokenizers", gpl_ident)
    # another crate unreachable from the root is still named (only BUILD_TIME_CRATES are not)
    other = json.loads(json.dumps(build_only))
    other["components"][0]["name"] = "icu_planted"
    other["components"][0]["licenses"] = [{"expression": "Unicode-3.0"}]
    assert run("tokenizers", other)
    # D-116: Pillow's decided libraries pass when named; a licence change fails
    freetype = {"components": [_crate("FreeType", "FTL", scope="optional")]}
    assert run("pillow", freetype, _named_text("FreeType")) == []
    assert run("pillow", freetype)
    gpl_freetype = {"components": [_crate("FreeType", "GPL-2.0-only")]}
    assert run("pillow", gpl_freetype, _named_text("FreeType"))
    jpeg = {"components": [{**_crate("libjpeg / libjpeg-turbo", None), "licenses": [
        {"license": {"id": "IJG"}}, {"license": {"id": "BSD-3-Clause"}}]}]}  # fmt: skip
    assert run("pillow", jpeg, _named_text("libjpeg-turbo")) == []
    # the wheel itself in auditwheel's SBOM; libXau with no licence, at the version read
    xau = {"name": "libXau", "version": "1.0.9-3.el8", "licenses": []}
    pillow_root = {"name": "Pillow", "version": "13.0.0", "bom-ref": "pkg:pypi/pillow@13.0.0"}
    auditwheel = {"metadata": {"component": pillow_root}, "components": [pillow_root, xau]}
    assert run("pillow", auditwheel, _named_text("libXau")) == []
    newer = {"components": [{**xau, "version": "1.0.12"}]}
    assert run("pillow", newer, _named_text("libXau"))
    # an SBOM entry for a library the wheel does not hold, until the wheel holds it
    fribidi = {"components": [_crate("FriBiDi", "LGPL-2.1-or-later", scope="optional")]}
    assert run("pillow", fribidi, files={"pillow": ["PIL/_imaging.so"]}) == []
    assert run("pillow", fribidi, files={"pillow": ["pillow.libs/libfribidi-1a2b.so.0"]})
    # OpenSSL in cryptography's sbom.json, read at 4.0.3; a decided licence of one wheel does
    # not reach another
    openssl = {"components": [{"name": "openssl", "version": "4.0.3"}]}
    assert run("cryptography", openssl) == []
    assert run("cryptography", {"components": [{"name": "openssl", "version": "4.0.4"}]})
    assert run("hf-xet", openssl)
    assert run("hf-xet", freetype, _named_text("FreeType"))
    # the name alone is not enough: the text also names the licence that made it named
    dfs = {"components": [_crate("planted", "Unicode-DFS-2016")]}
    assert run("hf-xet", dfs, lambda w: "planted (Unicode-DFS-2016)") == []
    assert run("hf-xet", dfs, lambda w: "planted (Unicode-3.0)")
    # an MPL-2.0 crate in `mpl_bundled` for hf-xet is not accepted in another wheel's SBOM
    colored = {"components": [_crate("colored", "MPL-2.0")]}
    assert run("hf-xet", colored, _named_text("colored")) == []
    assert run("pydantic-core", colored, _named_text("colored"))


def rust_wheel_problems(installed: dict[str, tuple[str, int]], runtime: set[str]) -> list[str]:
    """`installed` maps each installed runtime wheel to (its WHEEL generator, the number of
    components its SBOMs list). Every wheel of RUST_WHEELS is locked, installed and has a
    non-empty SBOM; a wheel built by maturin that RUST_WHEELS does not list is a problem."""
    problems = []
    for name in sorted(RUST_WHEELS):
        if name not in runtime:
            problems.append(f"{name}: not in the runtime lock (update RUST_WHEELS)")
        elif name not in installed:
            problems.append(f"{name}: not installed, so its SBOM was not read")
        elif installed[name][1] == 0:
            problems.append(f"{name}: no SBOM component (a Rust wheel's crates are unread)")
    for name, (generator, _) in sorted(installed.items()):
        if "maturin" in generator.lower() and name not in RUST_WHEELS:
            problems.append(f"{name}: built by maturin but not in RUST_WHEELS")
    return problems


def test_every_runtime_rust_wheel_carries_an_sbom__SEC_301():
    runtime = set(licence_scan.locked_names(RUNTIME_LOCK))
    installed = {}
    for name, dist in _installed_runtime_wheels().items():
        wheel = dist.read_text("WHEEL") or ""
        generator = " ".join(line for line in wheel.splitlines() if line.startswith("Generator"))
        installed[name] = (generator, len(_sbom_components(dist)))
    assert rust_wheel_problems(installed, runtime) == []
    # planted: each Rust wheel's SBOM gone or empty, a Rust wheel not installed, a new maturin
    # wheel nobody listed
    for name in RUST_WHEELS:
        assert rust_wheel_problems({**installed, name: (installed[name][0], 0)}, runtime)
        assert rust_wheel_problems({k: v for k, v in installed.items() if k != name}, runtime)
    planted = {**installed, "new-rust-wheel": ("Generator: maturin (1.16.0)", 10)}
    assert rust_wheel_problems(planted, runtime) == [
        "new-rust-wheel: built by maturin but not in RUST_WHEELS"
    ]
    assert rust_wheel_problems(installed, runtime - {"rpds-py"})


# pywin32 312 (Windows only; no SBOM): the licence files of its win_amd64 wheel, read for D-122.
PYWIN32_VERSION = "312"
PYWIN32_LICENCE_FILES = {
    "adodbapi/license.txt": "GNU LESSER GENERAL PUBLIC LICENSE",  # LGPL-2.1, D-122
    "com/License.txt": "Redistribution and use in source and binary forms",  # BSD-3-Clause
    "com/win32comext/mapi/src/MAPIStubLibrary/LICENSE": "MIT License",
    "isapi/README.txt": "Blackdog Software",  # no licence text; isapi's files: MIT-CMU form
    "pythonwin/License.txt": "Redistribution and use in source and binary forms",
    "pythonwin/Scintilla/License.txt": "License for Scintilla and SciTE",  # D-122
    "pythonwin/pywin/idle/LICENSE.txt": "PSF LICENSE AGREEMENT FOR PYTHON",  # PSF stack
    "win32/License.txt": "Redistribution and use in source and binary forms",
}


def pywin32_licence_problems(version: str, licence_files: dict[str, str]) -> list[str]:
    """`licence_files` maps each file under `*.dist-info/licenses/` to its text. A version not
    read, a licence file not read, a missing one, or one whose text changed is a problem."""
    if version != PYWIN32_VERSION:
        return [f"pywin32 {version}: its wheel's bundled licences were read at {PYWIN32_VERSION}"]
    problems = [
        f"pywin32: licence file {p} was not read"
        for p in sorted(licence_files)
        if p not in PYWIN32_LICENCE_FILES
    ]
    for path, marker in sorted(PYWIN32_LICENCE_FILES.items()):
        if path not in licence_files:
            problems.append(f"pywin32: licence file {path} is gone")
        elif marker not in licence_files[path]:
            problems.append(f"pywin32: licence file {path} changed")
    return problems


def test_pywin32_bundled_licences_are_the_ones_read__SEC_301():
    import importlib.metadata

    assert "pywin32" in licence_scan.locked_names(RUNTIME_LOCK)
    try:
        dist = importlib.metadata.distribution("pywin32")
    except importlib.metadata.PackageNotFoundError:
        dist = None
    # it installs on Windows only (marker sys_platform == 'win32'), where its files are read
    assert (dist is not None) is (sys.platform == "win32")
    if dist is not None:
        texts = {}
        for file in dist.files or []:
            parts = str(file).replace("\\", "/").split("/")
            if len(parts) > 2 and parts[0].endswith(".dist-info") and parts[1] == "licenses":
                texts["/".join(parts[2:])] = Path(file.locate()).read_text(
                    encoding="utf-8", errors="replace"
                )
        assert pywin32_licence_problems(dist.version, texts) == []
    # planted: a new licence file, a changed adodbapi licence, a dropped one, a new version
    read = {path: f"... {marker} ..." for path, marker in PYWIN32_LICENCE_FILES.items()}
    assert pywin32_licence_problems("312", read) == []
    assert pywin32_licence_problems("312", {**read, "new/COPYING": "GPL"})
    assert pywin32_licence_problems(
        "312", {**read, "adodbapi/license.txt": "GNU GENERAL PUBLIC LICENSE Version 3"}
    )
    assert pywin32_licence_problems("312", {k: v for k, v in read.items() if "Scintilla" not in k})
    assert pywin32_licence_problems("313", read)


def test_a_component_named_like_its_wheel_is_checked__SEC_301():
    """R4-F2: only the SBOM's root component is skipped (the licence scan reads the wheel's own
    licence); a component that merely has the wheel's name is checked like any other."""
    policy = licence_scan.load_policy()

    def run(wheel, document):
        return bundled_licence_problems(
            {wheel: [document]}, lambda w: "", lambda w: "", policy.mpl_bundled, policy.allow
        )

    root = {
        "name": "hf_xet",
        "version": "1.8.0",
        "bom-ref": "ref:root",
        "purl": "pkg:cargo/hf_xet@1",
    }
    gpl = _crate("hf-xet", "GPL-3.0-only", purl="pkg:cargo/hf-xet@1.8.0")
    # a GPL crate named like the wheel, not the root, fails; so does one with no licence
    assert run("hf-xet", {"metadata": {"component": root}, "components": [gpl]})
    assert run("hf-xet", {"components": [gpl]})
    for other in ("tokenizers", "pydantic-core", "rpds-py"):
        crate = _crate(other, "GPL-3.0-only", purl=f"pkg:cargo/{other}@1.0.0")
        assert run(other, {"metadata": {"component": root}, "components": [crate]})
    assert run("hf-xet", {"metadata": {"component": root}, "components": [_crate("hf-xet", None)]})
    # the root itself, listed among the components with no licence, by bom-ref or by purl
    listed = {"name": "hf_xet", "version": "1.8.0", "bom-ref": "ref:root"}
    assert run("hf-xet", {"metadata": {"component": root}, "components": [listed]}) == []
    by_purl = {"name": "hf_xet", "version": "1.8.0", "purl": "pkg:cargo/hf_xet@1"}
    assert run("hf-xet", {"metadata": {"component": root}, "components": [by_purl]}) == []
    # a root with no bom-ref and no purl matches nothing
    assert run("hf-xet", {"metadata": {"component": {"name": "hf_xet"}}, "components": [gpl]})


def test_an_allow_list_component_is_not_named_in_notice__SEC_301():
    """R4-F3, D-123: OpenSSL in `cryptography` is Apache-2.0, on the allow-list, so NOTICE does
    not name it and no text claims a decision accepted it; the register note keeps the record
    of what was read."""
    assert _notice_text("cryptography") == ""
    note = _register_text("cryptography")
    assert "OpenSSL 4.0.3" in note and "Apache License 2.0" in note
    assert "named under D-120" not in note and "accepted and named" not in note
    assert "OpenSSL" not in (REPO / "NOTICE").read_text(encoding="utf-8")


def test_register_notes_record_the_wheels_read_on_each_platform__SEC_302():
    """R4-F4: the `cryptography` and Pillow notes say which platforms' wheels were read and
    what the Linux wheels showed."""
    crypto = " ".join(_register_text("cryptography").split())
    assert "Only the macOS arm64 wheel was read" not in crypto
    for word in ("macOS arm64", "win_amd64", "manylinux", "x86_64", "aarch64", "cp311-abi3"):
        assert word in crypto, word
    assert re.search(r"not read[^.]{0,200}(musllinux|ppc64le|armv7l|cp315)", crypto, re.I)
    pillow = " ".join(_register_text("pillow").split())
    for word in ("auditwheel.cdx.json", "libXau 1.0.9-3.el8", "X11", "win_amd64", "manylinux"):
        assert word in pillow, word
    assert re.search(r"not read[^.]{0,200}(macOS x86_64|cp312|win_arm64)", pillow, re.I)


# --- the licence files of runtime wheels with compiled code and no SBOM (SEC-301, R4-F1) -----

# Each runtime wheel that carries compiled code and no SBOM has its licence files read by hand,
# at one version, recorded as `licence_files_read` in its register entry, or in policy.toml's
# `[licence_files_read]` when the wheel is a transitive dependency with no register entry. A
# new version fails until the files are read again. Read elsewhere: `pywin32` (its own test),
# the 14 grammar wheels (their test reads the files of every installed wheel) and `pypdfium2`
# (the licence override of policy.toml names its version).
LICENCE_FILE_WHEELS = {
    "numpy", "lxml", "psutil", "cffi", "pyyaml", "regex", "charset-normalizer", "tree-sitter",
}  # fmt: skip
LICENCE_FILES_READ_ELSEWHERE = {"pywin32", "pypdfium2", *GRAMMAR_PACKAGES}


def _licence_files_read_record() -> dict[str, str]:
    register = tomllib.loads((REPO / "supply-chain" / "register.toml").read_text(encoding="utf-8"))
    record = {
        licence_scan.normalize_name(name): entry["licence_files_read"]
        for name, entry in register.items()
        if "licence_files_read" in entry
    }
    policy = tomllib.loads((REPO / "supply-chain" / "policy.toml").read_text(encoding="utf-8"))
    for name, version in policy.get("licence_files_read", {}).items():
        assert licence_scan.normalize_name(name) not in record, name  # one place per wheel
        record[licence_scan.normalize_name(name)] = version
    return record


def licence_files_read_problems(
    record: dict[str, str], lock_text: str, installed_native: set[str]
) -> list[str]:
    """`record` maps a wheel to the version whose licence files were read; `lock_text` is the
    runtime lock; `installed_native` the installed runtime wheels with compiled code and no
    SBOM. Each wheel of LICENCE_FILE_WHEELS is recorded and locked at the recorded version (a
    lock holding another version, or two, fails); an installed wheel with compiled code and no
    SBOM that nothing reads is a problem."""
    locked: dict[str, set[str]] = {}
    for package in tomllib.loads(lock_text).get("package", []):
        locked.setdefault(licence_scan.normalize_name(package["name"]), set()).add(
            package["version"]
        )
    problems = []
    for name in sorted(LICENCE_FILE_WHEELS):
        if name not in record:
            problems.append(f"{name}: no licence_files_read version recorded")
        elif name not in locked:
            problems.append(f"{name}: recorded but not in the runtime lock")
        elif locked[name] != {record[name]}:
            problems.append(
                f"{name}: licence files read at {record[name]}, locked at {sorted(locked[name])}"
            )
    for name in sorted(set(record) - LICENCE_FILE_WHEELS):
        problems.append(f"{name}: recorded but not in LICENCE_FILE_WHEELS")
    for name in sorted(installed_native - LICENCE_FILE_WHEELS - LICENCE_FILES_READ_ELSEWHERE):
        problems.append(f"{name}: compiled code and no SBOM, and its licence files are not read")
    return problems


def _installed_native_wheels_without_sbom() -> set[str]:
    native = re.compile(r"\.(?:so|pyd|dylib|dll)(?:\.|$)")
    return {
        name
        for name, dist in _installed_runtime_wheels().items()
        if not _sbom_documents(dist)
        and any(
            native.search(str(f).replace("\\", "/").rsplit("/", 1)[-1]) for f in dist.files or []
        )
    }


def test_licence_files_of_wheels_without_an_sbom_are_read_at_the_locked_version__SEC_301():
    record = _licence_files_read_record()
    lock_text = RUNTIME_LOCK.read_text(encoding="utf-8")
    installed = _installed_native_wheels_without_sbom()
    assert licence_files_read_problems(record, lock_text, installed) == []
    # the installed set holds the wheels the audit named (every one has compiled code here)
    assert installed - LICENCE_FILES_READ_ELSEWHERE <= LICENCE_FILE_WHEELS
    assert {"numpy", "lxml", "psutil", "regex", "charset-normalizer", "tree-sitter"} <= installed
    # planted: one locked version bumped in a copy of the lock text, for each wheel
    for name in sorted(LICENCE_FILE_WHEELS):
        version = record[name]
        header = f'name = "{name}"\nversion = "{version}"'
        assert header in lock_text, name
        bumped = lock_text.replace(header, header.replace(version, version + ".1"))
        problems = licence_files_read_problems(record, bumped, installed)
        assert [p for p in problems if p.startswith(f"{name}:")], (name, problems)
        assert len(problems) == 1, problems
    # planted: a wheel recorded at another version, a missing record, a stale record, a new
    # compiled wheel nobody reads, a second locked version
    assert licence_files_read_problems({**record, "numpy": "2.5.4"}, lock_text, installed)
    assert licence_files_read_problems(
        {k: v for k, v in record.items() if k != "lxml"}, lock_text, installed
    )
    assert licence_files_read_problems({**record, "extra-wheel": "1"}, lock_text, installed)
    assert licence_files_read_problems(record, lock_text, installed | {"new-native-wheel"})
    two = lock_text + '\n[[package]]\nname = "numpy"\nversion = "9.9.9"\n'
    assert licence_files_read_problems(record, two, installed)
    # a wheel the lock no longer holds
    gone = lock_text.replace('name = "psutil"\n', 'name = "psutil-gone"\n')
    assert licence_files_read_problems(record, gone, installed)


GRAMMAR_WHEEL_FILES = re.compile(
    r"^(?:[\w.-]+\.dist-info/[\w.-]+(?:/[\w.-]+)?"  # dist-info files and licences
    r"|[\w-]+/(?:__init__\.pyi?|__pycache__/[\w.-]+\.pyc|py\.typed|binding\.c"
    # the abi3 extension: `.abi3.so` on POSIX, plain `.pyd` on Windows (FBU2-F1)
    r"|_binding(?:\.[\w.-]+)?\.(?:so|pyd)"
    r"|queries/[\w.-]+\.scm))$"
)


def grammar_wheel_extras(files: list[str]) -> list[str]:
    """Files of a grammar wheel beyond its own parser, stubs, queries and licence: a third-party
    component would show up here. Limit: the compiled library's contents are not read."""
    return sorted(f for f in files if not GRAMMAR_WHEEL_FILES.match(f.replace("\\", "/")))


def test_grammar_wheels_bundle_no_third_party_component__SEC_301():
    import importlib.metadata

    register = tomllib.loads((REPO / "supply-chain" / "register.toml").read_text(encoding="utf-8"))
    grammars = {n for n in register if n.startswith("tree-sitter-")}
    assert len(grammars) == 14
    seen = set()
    for dist in importlib.metadata.distributions():
        name = licence_scan.normalize_name(dist.metadata["Name"])
        if name not in grammars:
            continue
        seen.add(name)
        files = [str(f) for f in dist.files or []]
        assert grammar_wheel_extras(files) == [], name
        # the wheel's licence is the MIT text, and binding.c includes Python.h alone
        licences = [f for f in dist.files if f.name == "LICENSE"]
        assert licences and "Permission is hereby granted" in licences[0].read_text(), name
        (binding,) = [f for f in dist.files if f.name == "binding.c"]
        includes = re.findall(r"#\s*include\s*[<\"]([^>\"]+)", binding.read_text())
        assert includes == ["Python.h"], (name, includes)
        # the register entry records that the wheel was read
        assert "no third-party component bundled" in register[name]["note"], name
    assert seen == grammars, sorted(grammars - seen)
    # planted: a vendored copy of ICU's headers in a grammar wheel, a stray library, a missing
    # record of the read
    clean = [
        "tree_sitter_go/binding.c",
        "tree_sitter_go/queries/tags.scm",
        "tree_sitter_go-0.25.0.dist-info/licenses/LICENSE",
        # FBU2-F1: the abi3 extension as each system installs it (Windows: no middle part)
        "tree_sitter_go/_binding.abi3.so",
        "tree_sitter_go/_binding.pyd",
        "tree_sitter_go/_binding.cp313-win_amd64.pyd",
        "tree_sitter_go\\_binding.pyd",
    ]
    assert grammar_wheel_extras(clean) == []
    # a library under another name, or a second extension, is still an extra
    assert grammar_wheel_extras(["tree_sitter_go/_binding.dll", "tree_sitter_go/_other.pyd"]) == [
        "tree_sitter_go/_binding.dll",
        "tree_sitter_go/_other.pyd",
    ]
    planted = [*clean, "tree_sitter_go/unicode/utf8.h", "tree_sitter_go.libs/libicu.so"]
    assert grammar_wheel_extras(planted) == [
        "tree_sitter_go.libs/libicu.so",
        "tree_sitter_go/unicode/utf8.h",
    ]


def test_lxml_register_entry_is_no_longer_planned__SEC_302():
    register = tomllib.loads((REPO / "supply-chain" / "register.toml").read_text(encoding="utf-8"))
    assert "planned" not in register["lxml"]
    assert isinstance(register["lxml"]["size_bytes"], int) and register["lxml"]["size_bytes"] > 0


# --- grammar wheels (spec 03 section 12, ING-246) -------------------------------------------------

GRAMMAR_FUNCTIONS = {
    "tree_sitter_python": ["language"],
    "tree_sitter_javascript": ["language"],
    "tree_sitter_typescript": ["language_typescript", "language_tsx"],
    "tree_sitter_java": ["language"],
    "tree_sitter_c": ["language"],
    "tree_sitter_cpp": ["language"],
    "tree_sitter_c_sharp": ["language"],
    "tree_sitter_go": ["language"],
    "tree_sitter_rust": ["language"],
    "tree_sitter_ruby": ["language"],
    "tree_sitter_php": ["language_php", "language_php_only"],
    "tree_sitter_bash": ["language"],
    "tree_sitter_sql": ["language"],
    "tree_sitter_kotlin": ["language"],
}


@pytest.mark.parametrize(
    ("module", "function"),
    [(m, f) for m, fs in GRAMMAR_FUNCTIONS.items() for f in fs],
)
def test_grammar_wheels_load__ING_246(module, function):
    import importlib

    import tree_sitter

    grammar = importlib.import_module(module)
    language = tree_sitter.Language(getattr(grammar, function)())
    assert language.abi_version >= tree_sitter.MIN_COMPATIBLE_LANGUAGE_VERSION
    assert language.abi_version <= tree_sitter.LANGUAGE_VERSION
    # the locked tree-sitter accepts the grammar: a parser takes it and parses an empty file
    parser = tree_sitter.Parser(language)
    assert parser.parse(b"").root_node is not None


def test_every_grammar_wheel_is_in_the_register_and_the_lock__ING_121():
    register = tomllib.loads((REPO / "supply-chain" / "register.toml").read_text(encoding="utf-8"))
    lock = tomllib.loads((REPO / "uv.lock").read_text(encoding="utf-8"))
    locked = {licence_scan.normalize_name(p["name"]) for p in lock["package"]}
    for name in GRAMMAR_PACKAGES:
        assert name in register, name
        assert name in locked, name
    # each module of GRAMMAR_FUNCTIONS belongs to a listed wheel (distribution name = module
    # name with `_` as `-`)
    assert {m.replace("_", "-") for m in GRAMMAR_FUNCTIONS} == set(GRAMMAR_PACKAGES)


GRAMMAR_PLATFORMS = ("Windows x64", "macOS arm64", "Linux x64", "Linux arm64")
GRAMMAR_PYTHONS = (12, 13)


def _wheel_platforms(platform_tag: str) -> set[str]:
    found = set()
    for part in platform_tag.split("."):
        if part in {"win_amd64"}:
            found.add("Windows x64")
        elif part == "universal2" or (part.startswith("macosx_") and part.endswith("_arm64")):
            found.add("macOS arm64")
        elif part.startswith("manylinux") and part.endswith("_x86_64"):
            found.add("Linux x64")
        elif part.startswith("manylinux") and part.endswith("_aarch64"):
            found.add("Linux arm64")
        elif part == "any":
            found.update(GRAMMAR_PLATFORMS)
    return found


def _wheel_pythons(python_tag: str, abi_tag: str) -> set[int]:
    """The minor versions of CPython 3 a wheel installs on: its own (`cp313-cp313`), every later
    one for an `abi3` wheel of an earlier version (`cp310-abi3`), and all for `py3-none`."""
    found = set()
    for py in python_tag.split("."):
        for abi in abi_tag.split("."):
            if match := re.fullmatch(r"cp3(\d+)", py):
                minor = int(match.group(1))
                if abi == "abi3":
                    found.update(v for v in GRAMMAR_PYTHONS if v >= minor)
                elif abi == py and minor in GRAMMAR_PYTHONS:
                    found.add(minor)
            elif py in {"py3", "py30"} and abi == "none":
                found.update(GRAMMAR_PYTHONS)
    return found


def grammar_wheel_gaps(lock_text: str) -> list[str]:
    """ING-246: each grammar wheel of GRAMMAR_PACKAGES has, in the lock, a wheel for each of
    GRAMMAR_PLATFORMS on each of GRAMMAR_PYTHONS. Returns one line per grammar, platform and
    Python version that no locked wheel serves."""
    covered: dict[str, set[tuple[str, int]]] = {n: set() for n in GRAMMAR_PACKAGES}
    for package in tomllib.loads(lock_text).get("package", []):
        name = licence_scan.normalize_name(package["name"])
        if name not in covered:
            continue
        for wheel in package.get("wheels", []):
            filename = wheel["url"].rsplit("/", 1)[-1]
            if not filename.endswith(".whl"):
                continue
            _, python_tag, abi_tag, platform_tag = filename[: -len(".whl")].rsplit("-", 3)
            covered[name].update(
                (platform, minor)
                for platform in _wheel_platforms(platform_tag)
                for minor in _wheel_pythons(python_tag, abi_tag)
            )
    return [
        f"{name}: no wheel for {platform}, Python 3.{minor}"
        for name in GRAMMAR_PACKAGES
        for platform in GRAMMAR_PLATFORMS
        for minor in GRAMMAR_PYTHONS
        if (platform, minor) not in covered[name]
    ]


@pytest.mark.parametrize("lock", [RUNTIME_LOCK, REPO / "uv.lock"], ids=["runtime", "root"])
def test_every_grammar_has_a_locked_wheel_for_each_platform_and_python__ING_246(lock):
    text = lock.read_text(encoding="utf-8")
    assert grammar_wheel_gaps(text) == []
    # planted: one platform's wheel entries removed from a copy of the lock text, for each
    # platform; one removal per platform leaves the others, so only that platform is reported
    wheel_line = re.compile(r"^    \{ url = \"[^\"]*tree_sitter_go-[^\"]*\.whl\".*\n", re.M)
    lines = wheel_line.findall(text)
    assert len(lines) >= 4, lines
    for platform in GRAMMAR_PLATFORMS:
        kept = text
        for line in lines:
            filename = line.split('"')[1].rsplit("/", 1)[-1][: -len(".whl")]
            if platform in _wheel_platforms(filename.rsplit("-", 1)[-1]):
                kept = kept.replace(line, "")
        gaps = grammar_wheel_gaps(kept)
        assert gaps and all(g.startswith("tree-sitter-go: ") and platform in g for g in gaps), (
            platform,
            gaps,
        )
        assert len(gaps) == len(GRAMMAR_PYTHONS), gaps
    # a lock whose grammar wheels are cp313 builds only: every platform lacks Python 3.12
    wheels = "".join(
        f'    {{ url = "https://example.invalid/tree_sitter_go-0.25.0-cp313-cp313-{tag}.whl" }},\n'
        for tag in (
            "win_amd64",
            "macosx_11_0_arm64",
            "manylinux_2_17_x86_64",
            "manylinux_2_17_aarch64",
        )
    )
    only_313 = f'[[package]]\nname = "tree-sitter-go"\nversion = "0.25.0"\nwheels = [\n{wheels}]\n'
    go_gaps = [g for g in grammar_wheel_gaps(only_313) if g.startswith("tree-sitter-go: ")]
    assert go_gaps == [
        f"tree-sitter-go: no wheel for {platform}, Python 3.12" for platform in GRAMMAR_PLATFORMS
    ]
    # a wheel for another Python only (cp311 without abi3) serves neither 3.12 nor 3.13
    assert _wheel_pythons("cp311", "cp311") == set()
    assert _wheel_pythons("cp310", "abi3") == {12, 13}
    assert _wheel_pythons("cp313", "abi3") == {13}
    assert _wheel_pythons("py3", "none") == {12, 13}
    # musllinux alone is not a Linux x64 wheel for the glibc systems CI and users run
    assert _wheel_platforms("musllinux_1_2_x86_64") == set()
    assert _wheel_platforms("manylinux_2_17_x86_64.manylinux2014_x86_64") == {"Linux x64"}
    assert _wheel_platforms("macosx_10_9_x86_64") == set()


# --- the language model loads without pickle (SEC-110's intent) --------------------------------


def test_language_model_loads_without_pickle__ING_121():
    import importlib.resources
    import io
    import lzma

    import numpy

    data = importlib.resources.files("py3langid") / "data"
    models = [p for p in data.iterdir() if p.name.startswith("model")]
    assert models, "py3langid ships no model file"
    for model in models:
        raw = model.read_bytes()
        if model.name.endswith(".xz"):
            raw = lzma.decompress(raw)
        assert raw[:4] == b"PK\x03\x04", f"{model.name} is not an .npz (zip magic)"
        with numpy.load(io.BytesIO(raw), allow_pickle=False) as arrays:
            assert len(arrays.files) > 0


# --- no model hub in src/ (MOD-075, ING-121) ---------------------------------------------------


def scan_model_hub_use(root: Path) -> list[str]:
    """Findings: an import of `huggingface_hub` (any form), a `from_pretrained` call or
    attribute, a dynamic import of the package by a literal name, `getattr(x, "from_pretrained")`.

    Known limits (each has a test): a name built at run time is not seen.
    """
    problems = []
    for path in sorted(root.rglob("*.py")):
        where = path.relative_to(root).as_posix()
        tree = ast.parse(path.read_text(encoding="utf-8"), filename=where)
        for node in ast.walk(tree):
            line = f"{where}:{getattr(node, 'lineno', 0)}"
            if isinstance(node, ast.Import):
                for alias in node.names:
                    if alias.name.split(".")[0] == "huggingface_hub":
                        problems.append(f"{line}: import {alias.name}")
            elif isinstance(node, ast.ImportFrom):
                if (node.module or "").split(".")[0] == "huggingface_hub":
                    problems.append(f"{line}: from {node.module} import")
            elif isinstance(node, ast.Attribute) and node.attr == "from_pretrained":
                problems.append(f"{line}: from_pretrained")
            elif isinstance(node, ast.Name) and node.id == "from_pretrained":
                problems.append(f"{line}: from_pretrained")
            elif isinstance(node, ast.Call):
                func = node.func
                name = func.attr if isinstance(func, ast.Attribute) else getattr(func, "id", "")
                literals = [
                    a.value
                    for a in node.args
                    if isinstance(a, ast.Constant) and isinstance(a.value, str)
                ]
                if name in {"import_module", "__import__"} and any(
                    v.split(".")[0] == "huggingface_hub" for v in literals
                ):
                    problems.append(f"{line}: dynamic import of huggingface_hub")
                if name == "getattr" and "from_pretrained" in literals:
                    problems.append(f"{line}: getattr from_pretrained")
    return problems


def test_no_model_hub_import_in_src__ING_121(tmp_path):
    assert python_files(SRC), "src/ holds no module, so the scan would pass for nothing"
    assert scan_model_hub_use(SRC) == []
    planted = {
        "a.py": "import huggingface_hub\n",
        "b.py": "from huggingface_hub import hf_hub_download\n",
        "c.py": "from huggingface_hub.utils import tqdm\n",
        "d.py": "import huggingface_hub.file_download as f\n",
        "e.py": "from tokenizers import Tokenizer\nt = Tokenizer.from_pretrained('x')\n",
        "f.py": "load = tok.from_pretrained\n",
        "g.py": "import importlib\nm = importlib.import_module('huggingface_hub.utils')\n",
        "h.py": "m = __import__('huggingface_hub')\n",
        "i.py": "f = getattr(Tokenizer, 'from_pretrained')\n",
    }
    for name, source in planted.items():
        write_module(tmp_path, f"pkg/{name}", source)
    write_module(
        tmp_path, "pkg/ok.py", "from tokenizers import Tokenizer\nT = Tokenizer.from_file(p)\n"
    )
    found = scan_model_hub_use(tmp_path)
    for name in planted:
        assert any(line.startswith(f"pkg/{name}:") for line in found), (name, found)
    assert not any(line.startswith("pkg/ok.py") for line in found)
    # known limit: a name built at run time passes
    write_module(
        tmp_path,
        "pkg/z.py",
        "import importlib\nm = importlib.import_module('hugging' + 'face_hub')\n",
    )
    assert not any(line.startswith("pkg/z.py") for line in scan_model_hub_use(tmp_path))


# --- hf-xet is installed with its MPL-2.0 crates named (D-119) ---------------------------------

RUNTIME_PYPROJECT = REPO / "plugin" / "runtime" / "pyproject.toml"


def hf_xet_problems(pyproject: dict, lock: dict) -> list[str]:
    """What keeps `hf-xet` out of a project: an `exclude-dependencies` or `override-dependencies`
    entry for it, a recorded exclusion in the lock, or a lock without the package."""
    problems = []
    uv = pyproject.get("tool", {}).get("uv", {})
    for key in ("exclude-dependencies", "override-dependencies"):
        if any(
            licence_scan.normalize_name(re.split(r"[;<>=! ]", n)[0]) == "hf-xet"
            for n in uv.get(key, [])
        ):
            problems.append(f"{key} names hf-xet")
    if "hf-xet" in {
        licence_scan.normalize_name(n) for n in lock.get("manifest", {}).get("excludes", [])
    }:
        problems.append("the lock records an exclusion of hf-xet")
    if not any(licence_scan.normalize_name(p["name"]) == "hf-xet" for p in lock.get("package", [])):
        problems.append("the lock does not hold hf-xet")
    return problems


def test_hf_xet_is_locked_in_both_locks_with_its_crates_named__SEC_301():
    for pyproject_path, lock_path in (
        (REPO / "pyproject.toml", REPO / "uv.lock"),
        (RUNTIME_PYPROJECT, RUNTIME_LOCK),
    ):
        pyproject = tomllib.loads(pyproject_path.read_text(encoding="utf-8"))
        lock = tomllib.loads(lock_path.read_text(encoding="utf-8"))
        assert hf_xet_problems(pyproject, lock) == [], pyproject_path.parent.name
    # each bundled crate of the policy names a wheel that both locks hold
    policy = licence_scan.load_policy()
    for crate, entry in policy.mpl_bundled.items():
        for lock_path in (REPO / "uv.lock", RUNTIME_LOCK):
            assert entry.wheel in licence_scan.locked_names(lock_path), (crate, lock_path.name)
    # a planted exclusion, a recorded exclusion and a missing package each fail
    pyproject = {"tool": {"uv": {"exclude-dependencies": ["hf-xet"]}}}
    held = {"package": [{"name": "hf_xet", "version": "1.8.0"}]}
    assert hf_xet_problems({}, held) == []
    assert hf_xet_problems(pyproject, held) == ["exclude-dependencies names hf-xet"]
    marker = {"tool": {"uv": {"override-dependencies": ["hf-xet; sys_platform == 'never'"]}}}
    assert hf_xet_problems(marker, held) == ["override-dependencies names hf-xet"]
    recorded = {**held, "manifest": {"excludes": ["hf-xet"]}}
    assert hf_xet_problems({}, recorded) == ["the lock records an exclusion of hf-xet"]
    assert hf_xet_problems({}, {}) == ["the lock does not hold hf-xet"]
