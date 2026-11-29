"""Supply-chain checks, part 1: licence scan, review register, advisory audit, source scans.

The lock-file checks (hashes, wheels, cutoff, closure) are in test_lock_checks.py.
"""

import ast
import json
import sys
import tomllib
from pathlib import Path

import pytest

REPO = Path(__file__).resolve().parents[2]
SC_DIR = REPO / "tools" / "supply_chain"
FIXTURES = Path(__file__).resolve().parent / "fixtures"
SRC = REPO / "src" / "retrellysrag"

if str(SC_DIR) not in sys.path:
    sys.path.insert(0, str(SC_DIR))

import advisory_audit  # noqa: E402
import licence_scan  # noqa: E402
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
        "PSF-2.0", "Zlib", "CC0-1.0",
    }  # fmt: skip
    assert set(policy.mpl_approved) == {"certifi", "tqdm"}  # D-045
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


def test_environment_passes_licence_scan__MST_022(policy):
    findings = licence_scan.scan_environment(policy)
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


def test_licence_scan_main_exit_codes__SEC_301(capsys):
    assert licence_scan.main([]) == 0
    out = capsys.readouterr().out
    assert "licence scan: 0 failures" in out
    # A lock package no CI system installs is listed with its review (SEC-301, strict list).
    assert "installed by no CI system" in out
    if sys.platform != "win32":
        # Lock packages another CI system installs (pywin32) are named; Windows installs all.
        assert "not installed on this system" in out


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


def test_register_covers_direct_dependencies__SEC_302(capsys):
    assert register_check.main([]) == 0
    assert "register: 0 problems" in capsys.readouterr().out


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
    return sorted(p for p in root.rglob("*.py") if "__pycache__" not in p.parts)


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
        tree = ast.parse(path.read_text(encoding="utf-8"), filename=str(path))
        for module in sorted(imported_modules(tree) & WORD_VECTOR_LIBS):
            problems.append(f"{path.name}: imports {module}")
        for node in ast.walk(tree):
            if isinstance(node, ast.Call) and called_name(node) in TRAIN_CALLS:
                problems.append(f"{path.name}:{node.lineno}: calls {called_name(node)}")
    return problems


def scan_llama_imports(root: Path) -> list[str]:
    problems = []
    for path in python_files(root):
        tree = ast.parse(path.read_text(encoding="utf-8"), filename=str(path))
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
        tree = ast.parse(path.read_text(encoding="utf-8"), filename=str(path))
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
    assert licence_scan.main([]) == 0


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


def test_register_on_the_repository_is_fully_reviewed__SEC_302(capsys):
    assert register_check.main([]) == 0
    out = capsys.readouterr().out
    assert "unreviewed release history" not in out
    registered = tomllib.loads(
        (REPO / "supply-chain" / "register.toml").read_text(encoding="utf-8")
    )
    assert all(entry["release_history_checked"] is True for entry in registered.values())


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
