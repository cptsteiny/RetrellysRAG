"""RDM-101: no forward dependency. M0 holds no capability the map places in a later milestone.

The production tool catalog is empty, the configuration registry holds only the M0 keys, and
the suite runs with no package extra installed.
"""

from __future__ import annotations

import re
from importlib import metadata
from pathlib import Path

from retrellysrag.config.registry import KeyRegistry, default_registry
from retrellysrag.mcp.catalog import PRODUCTION_CATALOG
from retrellysrag.mcp.toolspec import Catalog, ToolSpec
from tests.support.spec_tables import SPECS, section_lines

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

# Keys of the M0 registry: the `data.*` keys of spec 02's M0 parts (spec 12 section 13). An
# explicit list, not a prefix: the other `data.*` keys (`data.keyword.*`, `data.vectors.*`,
# `data.ann.*` and the rest) belong to M1 or later and must not enter the registry in M0.
M0_KEYS = frozenset(
    {
        "data.home",
        "data.allow_unsafe_paths",
        "data.sqlite.synchronous",
        "data.sqlite.busy_timeout_ms",
        "data.sqlite.read_txn_max_s",
        "data.sqlite.wal_truncate_bytes",
        "data.text.compression_level",
        "data.tmp.max_age_hours",
        "data.worker.heartbeat_s",
        "data.worker.lapse_s",
        "data.worker.election_poll_s",
        "data.worker.max_running_jobs",
        "data.worker.max_cpu_heavy_jobs",
        "data.worker.max_crash_resumes",
        "data.jobs.retention_days",
        "data.migrations.keep_backups",
        "data.check.sample_pct",
        "data.querylog.busy_timeout_ms",
    }
)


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
    return sorted(s.key for s in registry.keys() if s.key not in M0_KEYS)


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
    assert len(milestones) == 44  # API-110: every tool of the index is read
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

    spec = KeySpec(
        key="tiers.tier",
        type="text",
        default="t0",
        basis="none",
        layers=frozenset({"default", "user"}),
        klass="A",
        aq=False,
        takes_effect="call",
    )
    assert later_keys(KeyRegistry([spec])) == ["tiers.tier"]
    # R3-F19: a `data.*` key of a later milestone is not an M0 key either.
    for key in ("data.keyword.trigram", "data.vectors.db_dtype", "data.ann.min_recall"):
        planted_key = KeySpec(
            key=key,
            type="bool",
            default=False,
            basis="none",
            layers=frozenset({"default", "user"}),
            klass="A",
            aq=False,
            takes_effect="call",
        )
        assert later_keys(KeyRegistry([planted_key])) == [key]

    assert installed_extra_packages(("pytest", "not-a-package-of-this-project")) == ["pytest"]
