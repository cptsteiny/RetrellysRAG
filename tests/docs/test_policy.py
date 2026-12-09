"""Policy checks of the intellectual-property register (master section 12, D-042).

MST-140: the screening and a user-facing notice exist. MST-141 and TIR-280: no registered
name carries the name of a published method. Each scan is a function of the thing it scans,
so the tests can plant a bad name and see the scan fail (a checker that cannot fail proves
nothing).
"""

from __future__ import annotations

import re
import sys
import tempfile
import types
from collections.abc import Iterable, Mapping
from functools import cache
from pathlib import Path
from typing import Protocol

ROOT = Path(__file__).resolve().parents[2]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from retrellysrag.config.registry import KeyRegistry, KeySpec  # noqa: E402
from retrellysrag.mcp.catalog import PRODUCTION_CATALOG  # noqa: E402
from retrellysrag.mcp.toolspec import Catalog, ToolSpec  # noqa: E402
from tests.support.fixture_tools import FIXTURE_CATALOG  # noqa: E402
from tests.support.job_kinds import make_kinds  # noqa: E402

NOTICE = ROOT / "NOTICE"
SCREENING = ROOT / "docs/research/07-ip-and-patent-screening.md"

# TIR-280: the published methods whose names no registered name may contain.
FORBIDDEN = (
    "GraphRAG",
    "LazyGraphRAG",
    "HippoRAG",
    "LinearRAG",
    "Contextual Retrieval",
    "DRIFT",
    "IRCoT",
    "RAG-Fusion",
)
_STRIP = str.maketrans("", "", "-_ ")


def _norm(text: str) -> str:
    return text.lower().translate(_STRIP)


_FORBIDDEN_NORM = tuple(_norm(f) for f in FORBIDDEN)


def offending(names: Iterable[str]) -> list[str]:
    """The names that contain a forbidden method name (case-insensitive, ignoring `-`, `_`
    and spaces)."""
    return sorted({n for n in names if any(f in _norm(n) for f in _FORBIDDEN_NORM)})


# One scan per kind of registered name.


def tool_names(catalog: Catalog) -> list[str]:
    return [t.name for t in catalog.all()]


def code_names(codes: Mapping[str, object]) -> list[str]:
    return list(codes)


def config_key_names(registry: KeyRegistry) -> list[str]:
    return [spec.key for spec in registry.keys()]


def job_kind_names(kinds: Mapping[str, object]) -> list[str]:
    return list(kinds)


def protocol_names(module: types.ModuleType) -> list[str]:
    return [
        name
        for name, obj in vars(module).items()
        if isinstance(obj, type)
        and getattr(obj, "_is_protocol", False)
        and obj is not Protocol
        and obj.__module__ == module.__name__
    ]


@cache
def _real_names() -> dict[str, list[str]]:
    """The registered names of every kind, read once per process (a test must not change them)."""
    from retrellysrag.config.registry import default_registry
    from retrellysrag.model.errors import catalog
    from retrellysrag.storage import protocols

    # M0 ships no production job kind (worker.main takes the table as an argument and
    # defaults to none), so the scan reads the test-only kinds too.
    with tempfile.TemporaryDirectory() as tmp:
        kinds = make_kinds(Path(tmp))
    return {
        "production tools": tool_names(PRODUCTION_CATALOG),
        "fixture tools": tool_names(FIXTURE_CATALOG),
        "error and notice codes": code_names(catalog()),
        "configuration keys": config_key_names(default_registry()),
        "job kinds": job_kind_names(kinds),
        "protocols": protocol_names(protocols),
    }


def test_ip_notice_present__MST_140() -> None:
    """MST-140 is a requirement on the text of two documents (the screening and a user-facing
    notice), so a check that the text names the screened claims is the test the requirement
    allows: a reworded notice that keeps these phrases keeps its intent, and a notice that
    loses one fails here. It is a document check and does not run code."""
    assert SCREENING.is_file()
    text = NOTICE.read_text(encoding="utf-8")
    for needle in (
        "US20250131289A1",
        "summaries.community_reports",
        "query.global_search",
        "query.community_pass",
        "not legal advice",
        "legal review",
    ):
        assert needle in text, needle
    assert "Apache License, Version 2.0" in text  # the existing text stays


def test_feature_names_descriptive__MST_141() -> None:
    names = _real_names()
    # The scans find something to scan, apart from the empty production catalog.
    assert names["fixture tools"] and names["error and notice codes"]
    assert names["configuration keys"] and names["job kinds"] and names["protocols"]
    for kind, found in names.items():
        assert offending(found) == [], kind


def test_registered_names_avoid_published_method_names__TIR_280() -> None:
    every = [n for found in _real_names().values() for n in found]
    assert offending(every) == []


def test_normalisation_ignores_case_and_separators__TIR_280() -> None:
    for name in (
        "graph_rag_index",
        "GRAPH-RAG",
        "lazy graph rag",
        "Hippo_RAG",
        "linear-rag",
        "contextual_retrieval_pass",
        "drift_search",
        "IRCoT",
        "rag_fusion",
        "x.rag-Fusion.y",
    ):
        assert offending([name]) == [name]
    clean = ["search", "tier_set", "query.global_search", "summaries.community_reports"]
    assert offending(clean) == []


def _tool(name: str) -> ToolSpec:
    return ToolSpec(name, "query", "test", (), lambda params, ctx: {})


def test_each_scan_fails_on_a_planted_bad_name__TIR_280() -> None:
    bad_tool = Catalog([_tool("search"), _tool("graph_rag_lookup")])
    assert offending(tool_names(bad_tool)) == ["graph_rag_lookup"]

    assert offending(code_names({"STO_OK": 1, "QRY_DRIFT_FOUND": 2})) == ["QRY_DRIFT_FOUND"]

    spec = KeySpec(
        key="data.hippo_rag.depth",
        type="int",
        default=1,
        basis="CAL",
        layers=frozenset({"default", "user"}),
        klass="A",
        aq=False,
        takes_effect="call",
    )
    assert offending(config_key_names(KeyRegistry([spec]))) == ["data.hippo_rag.depth"]

    assert offending(job_kind_names({"count_units": 1, "ircot_round": 2})) == ["ircot_round"]

    planted = types.ModuleType("planted_protocols")

    class LazyGraphRAGStore(Protocol):
        def get(self) -> None: ...

    class Registry(Protocol):
        def get(self) -> None: ...

    for cls in (LazyGraphRAGStore, Registry):
        cls.__module__ = planted.__name__
        setattr(planted, cls.__name__, cls)
    planted.Protocol = Protocol  # type: ignore[attr-defined]
    assert sorted(protocol_names(planted)) == ["LazyGraphRAGStore", "Registry"]
    assert offending(protocol_names(planted)) == ["LazyGraphRAGStore"]


def test_protocol_scan_finds_the_storage_protocols__TIR_280() -> None:
    from retrellysrag.storage import protocols

    found = protocol_names(protocols)
    for name in ("Registry", "CorpusStore", "OriginalsStore", "JobQueue", "WorkerLease"):
        assert name in found


def test_forbidden_list_matches_spec_row__TIR_280() -> None:
    text = (ROOT / "docs/specs/04-retrieval-tiers.md").read_text(encoding="utf-8")
    row = next(line for line in text.splitlines() if line.startswith("| TIR-280 "))
    listed = re.search(r"Published methods \(([^)]*)\)", row)
    assert listed is not None
    # The same list, both ways: a name the spec adds or reworded is a change here too.
    assert tuple(listed[1].split(", ")) == FORBIDDEN
