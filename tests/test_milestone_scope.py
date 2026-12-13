"""RDM-101: no forward dependency. The code holds no capability the map places in a later
milestone than the one being built.

The production tool catalog is empty, the configuration registry holds only the M0 keys and
the M1 keys registered so far (M1 is the milestone being built), and the suite runs with no
package extra installed.
"""

from __future__ import annotations

import re
from importlib import metadata
from pathlib import Path

from retrellysrag.config.registry import KeyRegistry, default_registry
from retrellysrag.mcp.catalog import PRODUCTION_CATALOG
from retrellysrag.mcp.toolspec import Catalog, ToolSpec
from tests.support.spec_tables import M0_KEYS, M1_KEYS, P2_INGEST_KEYS, SPECS, section_lines

API_SPEC = SPECS / "10-mcp-api.md"
_ROW = re.compile(r"^\| `([a-z_]+)` \|(?:[^|]*\|){5}\s*(M\d)\s*\|$")

# The packages of the extras of PLG-163 (spec 03 section 8.4, spec 09 MOD-252). The `vlm`
# extra names no package of its own. `openvino` and `ner` are the model runtimes.
EXTRA_PACKAGES = (
    "docling",
    "rapidocr",
    "rapidocr-onnxruntime",
    "tree-sitter-language-pack",
    "pysbd",
    "torch",
    "sentence-transformers",
    "spacy",
    "gliner",
    "openvino",
)

ALLOWED_KEYS = M0_KEYS | M1_KEYS | P2_INGEST_KEYS


def tool_milestones() -> dict[str, str]:
    """Tool name to milestone, read from the table of spec 10 section 10."""
    found: dict[str, str] = {}
    for line in section_lines(API_SPEC, "## 10. "):
        m = _ROW.match(line.strip())
        if m:
            found[m.group(1)] = m.group(2)
    return found


def later_tools(catalog: Catalog, milestones: dict[str, str]) -> list[str]:
    """Tools of ``catalog`` whose milestone is later than M0 (or that the table lacks)."""
    return sorted(t.name for t in catalog.all() if milestones.get(t.name, "M99") != "M0")


def later_keys(registry: KeyRegistry) -> list[str]:
    return sorted(s.key for s in registry.keys() if s.key not in ALLOWED_KEYS)


def installed_extra_packages(names: tuple[str, ...] = EXTRA_PACKAGES) -> list[str]:
    found = []
    for name in names:
        try:
            metadata.distribution(name)
        except metadata.PackageNotFoundError:
            continue
        found.append(name)
    return found


def test_no_capability_of_a_later_milestone__RDM_101() -> None:
    milestones = tool_milestones()
    assert {"search", "corpus_list", "work_next"} <= set(milestones)  # the index is read
    assert PRODUCTION_CATALOG.all() == []
    assert later_tools(PRODUCTION_CATALOG, milestones) == []
    assert later_keys(default_registry()) == []
    assert installed_extra_packages() == []


def test_scope_checks_fail_on_planted_later_capabilities__RDM_101(tmp_path: Path) -> None:
    milestones = tool_milestones()
    assert milestones["search"] == "M1" and milestones["work_next"] == "M4"
    planted = Catalog([ToolSpec("search", "query", "test", (), lambda params, ctx: {})])
    assert later_tools(planted, milestones) == ["search"]
    unknown = Catalog([ToolSpec("not_in_spec", "query", "test", (), lambda params, ctx: {})])
    assert later_tools(unknown, milestones) == ["not_in_spec"]

    from retrellysrag.config.registry import KeySpec

    def planted(key: str) -> KeySpec:
        return KeySpec(
            key=key,
            type="bool",
            default=False,
            basis="none",
            layers=frozenset({"default", "user"}),
            klass="A",
            aq=False,
            takes_effect="call",
        )

    # Keys spec 12 section 13 places in M2 (`data.neardup.max_clusters`, `tiers.t2.*`,
    # `models.provenance`), M3 (`tiers.pin`) and M4 (`budgets.*`). R3-F19: a `data.*` key of a
    # later milestone is not allowed either.
    later = (
        "data.neardup.max_clusters",
        "tiers.t2.original_weight",
        "models.provenance",
        "tiers.pin",
        "budgets.monthly.cap_usd",
    )
    for key in later:
        assert key not in ALLOWED_KEYS
        assert later_keys(KeyRegistry([planted(key)])) == [key]
        # Added to the shipped registry, a later key is found among the allowed ones.
        assert later_keys(KeyRegistry([*default_registry().keys(), planted(key)])) == [key]
    # The allowed set is the explicit M0 and M1 lists, not a prefix: an M1-looking key that
    # no M1 task registered is still refused.
    assert later_keys(KeyRegistry([planted("data.keyword.not_a_key")])) == [
        "data.keyword.not_a_key"
    ]

    assert installed_extra_packages(("pytest", "not-a-package-of-this-project")) == ["pytest"]
