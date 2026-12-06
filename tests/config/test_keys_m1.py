"""The configuration keys P1 reads (M1 P1 Task 5; spec 12 sections 2 and 5, CFG-001, CFG-100).

Every expectation is parsed from spec 12 (section 5's rows, CFG-007's table) and from the owner
tables (spec 02 section 20, spec 01 section 14), so the registry and the specs cannot drift.
"""

from __future__ import annotations

import re

import pytest

from retrellysrag.config.keys_m0 import M0_SPECS
from retrellysrag.config.keys_m1 import M1_SPECS
from retrellysrag.config.registry import Derived, KeySpec, default_registry
from retrellysrag.model.errors import RagError
from tests.support.spec_tables import (
    CONFIG_SPEC,
    SPECS,
    STORAGE_SPEC,
    code_names,
    section_lines,
)

DATA_SPEC = SPECS / "01-data-model-and-provenance.md"

# The keys P1's tasks read that M0 does not register (plan Task 5's table).
P1_KEYS = frozenset(
    {
        "ingest.history.searchable",
        "ingest.history.retention_versions",
        "ingest.history.retention_days",
        "data.keyword.split_identifiers",
        "data.keyword.trigram",
        "data.keyword.rebuild_batch_ids",
        "data.vectors.db_dtype",
        "data.vectors.headroom_pct",
        "data.vectors.compact_tombstone_pct",
        "data.vectors.search_block_rows",
        "data.vectors.delta_max_rows",
        "data.vectors.rebuild_batch_rows",
        "data.vectors.reuse_grace_hours",
        "data.vectors.sqlite_scan_rows",
        "hardware.search_threads",
        "hardware.max_open_vector_files",
        "data.worker.max_busy_s",  # STO-347, added 2026-12-05 (D-110)
    }
)

# Keys whose owner row states a floor above CFG-102's 0 (spec 02 section 20: "at least 1").
OWNER_MINIMUM = {"data.worker.max_busy_s": 1}

# --- reading spec 12 --------------------------------------------------------------------------


def _cells(line: str) -> list[str]:
    return [c.strip() for c in line.strip().strip("|").split("|")]


def _split_top(cell: str) -> list[str]:
    """Split on commas outside parentheses and backticks."""
    parts: list[str] = []
    depth = 0
    tick = False
    cur = ""
    for ch in cell:
        if ch == "`":
            tick = not tick
        elif ch == "(" and not tick:
            depth += 1
        elif ch == ")" and not tick:
            depth -= 1
        if ch == "," and depth == 0 and not tick:
            parts.append(cur.strip())
            cur = ""
        else:
            cur += ch
    parts.append(cur.strip())
    return parts


def _expand(names: list[str]) -> list[str]:
    prefix = names[0].rsplit(".", 1)[0] + "."
    return [names[0]] + [prefix + n.lstrip(".") if n.startswith(".") else n for n in names[1:]]


def _default(token: str) -> dict[str, object]:
    lit = "`[LIT]`" in token
    derived = "(derived)" in token
    text = re.sub(r"`\[(LIT|CAL)\]`", "", token)
    text = re.sub(r"\([^)]*\)", "", text).strip().strip("`").strip()
    return {"default": text, "lit": lit, "derived": derived}


def spec_12_rows() -> dict[str, dict[str, object]]:
    """Key rows of spec 12 sections 5.1 to 5.3 whose types and defaults are plain."""
    rows: dict[str, dict[str, object]] = {}
    for heading in ("### 5.1 ", "### 5.2 ", "### 5.3 "):
        for line in section_lines(CONFIG_SPEC, heading):
            if not line.startswith("| `"):
                continue
            cells = _cells(line)
            if len(cells) < 6:
                continue
            keys = _expand(code_names(cells[0].split(" (")[0]))
            if any("<" in k for k in keys):
                continue
            if cells[1].startswith("enum"):
                types = [("enum", tuple(code_names(cells[1])))] * len(keys)
            else:
                types = [(t, None) for t in _split_top(cells[1])]
                types = types * len(keys) if len(types) == 1 else types
            defaults = [_default(t) for t in _split_top(cells[2])]
            defaults = defaults * len(keys) if len(defaults) == 1 else defaults
            if len(types) != len(keys) or len(defaults) != len(keys):
                continue  # a row of a later milestone with a shape this parser does not read
            layers = set(re.findall(r"\b[UCPQ]\b", cells[3].split("(")[0]))
            for key, (type_, enum), default in zip(keys, types, defaults, strict=True):
                rows[key] = {
                    "type": type_,
                    "enum": enum,
                    **default,
                    "layers": layers,
                    "class": cells[4],
                    "aq": cells[5],
                }
    return rows


def takes_effect_table() -> dict[str, list[str]]:
    """CFG-007's table: point -> key patterns (a `*` pattern matches by prefix)."""
    table: dict[str, list[str]] = {}
    for line in section_lines(CONFIG_SPEC, "## 2. "):
        cells = _cells(line) if line.startswith("| `") else []
        if len(cells) != 2:
            continue
        point = code_names(cells[0])[0]
        if point not in ("connection", "job", "restart", "call"):
            continue
        names = code_names(cells[1])
        expanded: list[str] = []
        prefix = ""
        for name in names:
            if name.startswith("."):
                expanded.append(prefix + name.lstrip("."))
            else:
                expanded.append(name)
                prefix = name.rsplit(".", 1)[0] + "."
        table[point] = expanded
    return table


def expected_takes_effect(key: str, table: dict[str, list[str]]) -> str:
    for point in ("connection", "job", "restart"):
        for pattern in table.get(point, []):
            if pattern.endswith(".*") and key.startswith(pattern[:-1]):
                return point
            if pattern == key:
                return point
    return "call"


def _typed(type_: str, text: str) -> object:
    if type_ == "int":
        return int(text)
    if type_ == "number":
        return float(text)
    if type_ == "bool":
        return {"true": True, "false": False}[text]
    return text


def _letter(layer: str) -> str:
    return {"user": "U", "corpus": "C", "project": "P", "call": "Q"}[layer]


class _NoValues:
    """An effective view with no value set, for computing a derived default."""

    def get(self, key: str) -> object:
        return None


# --- the tests --------------------------------------------------------------------------------


def test_m1_keys_match_spec_12_rows__CFG_100() -> None:
    rows = spec_12_rows()
    table = takes_effect_table()
    specs = {s.key: s for s in M1_SPECS}
    assert set(specs) == P1_KEYS
    for key, spec in sorted(specs.items()):
        row = rows[key]
        assert spec.type == row["type"], key
        if row["enum"] is not None:
            assert spec.enum == row["enum"], key
        assert {_letter(layer) for layer in spec.layers - {"default"}} == row["layers"], key
        assert spec.klass == row["class"], key
        assert ("y" if spec.aq else "n") == row["aq"], key
        assert spec.takes_effect == expected_takes_effect(key, table), key
        assert spec.owner, key
        if row["derived"]:
            assert isinstance(spec.default, Derived), key
            default = spec.default.compute(_NoValues())
        else:
            assert not isinstance(spec.default, Derived), key
            default = spec.default
        # Every [LIT] and [CAL] default parses in its type and equals the row (CFG-905's rule).
        assert default == _typed(spec.type, str(row["default"])), key
        assert type(default) is type(_typed(spec.type, str(row["default"]))), key
        if spec.type in ("int", "number"):
            assert spec.basis == ("LIT" if row["lit"] else "CAL"), key
        else:
            assert spec.basis == "none", key

    registry = default_registry()
    names = [s.key for s in registry.keys()]
    assert len(names) == len(set(names))  # every key exactly once
    assert set(names) == {s.key for s in M0_SPECS} | P1_KEYS


def test_spec_12_parse_is_not_vacuous__CFG_100() -> None:
    rows = spec_12_rows()
    assert rows["data.vectors.sqlite_scan_rows"]["default"] == "20000"
    assert rows["hardware.search_threads"]["derived"] is True
    assert rows["hardware.max_open_vector_files"]["default"] == "16"
    assert rows["ingest.history.retention_days"]["default"] == "365"
    assert rows["ingest.history.searchable"]["layers"] == {"U", "C"}
    table = takes_effect_table()
    assert expected_takes_effect("data.vectors.headroom_pct", table) == "job"
    assert expected_takes_effect("hardware.max_open_vector_files", table) == "restart"
    assert expected_takes_effect("data.sqlite.synchronous", table) == "connection"
    assert expected_takes_effect("query.limit", table) == "call"


def _owner_rows() -> dict[str, tuple[str, str]]:
    """Type and default text of the owner tables: spec 02 section 20, spec 01 section 14."""
    rows: dict[str, tuple[str, str]] = {}
    for path, heading in ((STORAGE_SPEC, "## 20. "), (DATA_SPEC, "## 14. ")):
        for line in section_lines(path, heading):
            if not line.startswith("| `"):
                continue
            cells = _cells(line)
            names = code_names(cells[0])
            if len(cells) < 3 or not names or "." not in names[0]:
                continue
            rows[names[0]] = (cells[1], cells[2])
    return rows


def test_m1_keys_match_owner_tables__CFG_061() -> None:
    owners = _owner_rows()
    for spec in M1_SPECS:
        type_text, default_text = owners[spec.key]
        assert spec.type == {"integer": "int"}.get(type_text, type_text), spec.key
        lit = "`[LIT]`" in default_text
        numeric = spec.type in ("int", "number")
        if numeric:
            assert ("`[CAL]`" in default_text) or lit, f"{spec.key}: owner gives no label"
            assert spec.basis == ("LIT" if lit else "CAL"), spec.key
        if isinstance(spec.default, Derived):
            assert spec.default.rule == re.sub(r"\s*`\[(LIT|CAL)\]`", "", default_text), spec.key
            continue
        value = re.sub(r"`\[(LIT|CAL)\]`", "", default_text)
        value = re.sub(r"\([^)]*\)", "", value).strip().strip("`").strip()
        assert spec.default == _typed(spec.type, value), spec.key


def test_m1_key_ranges__CFG_102() -> None:
    registry = default_registry()
    for spec in M1_SPECS:
        if spec.type != "int":
            continue
        with pytest.raises(RagError) as exc:
            registry.validate(spec.key, -1, "user")
        assert exc.value.code == "CFG_VALUE_INVALID", spec.key
        # CFG-102's floor, or the narrower one its owner states (spec 02 section 20).
        assert spec.minimum == OWNER_MINIMUM.get(spec.key, 0), spec.key
        if spec.key.endswith("_pct"):
            assert spec.maximum == 100, spec.key
            with pytest.raises(RagError):
                registry.validate(spec.key, 101, "user")
            assert registry.validate(spec.key, 100, "user") == 100
    assert registry.validate("data.vectors.db_dtype", "float32", "user") == "float32"
    with pytest.raises(RagError) as exc:
        registry.validate("data.vectors.db_dtype", "float64", "user")
    assert exc.value.code == "CFG_VALUE_INVALID"


def test_corpus_keys_allow_corpus_layer__CFG_001() -> None:
    registry = default_registry()
    assert registry.validate("ingest.history.searchable", True, "corpus") is True
    assert registry.validate("ingest.history.retention_versions", 0, "corpus") == 0
    assert registry.validate("ingest.history.retention_days", 30, "corpus") == 30
    for key in ("ingest.history.retention_versions", "ingest.history.retention_days"):
        with pytest.raises(RagError) as exc:
            registry.validate(key, -1, "corpus")
        assert exc.value.code == "CFG_VALUE_INVALID", key
    # A user-only key is refused in the corpus layer (CFG-002).
    with pytest.raises(RagError) as exc:
        registry.validate("data.vectors.headroom_pct", 10, "corpus")
    assert exc.value.code == "CFG_KEY_NOT_WRITABLE"


def test_m1_specs_are_keyspecs__CFG_100() -> None:
    assert all(isinstance(spec, KeySpec) for spec in M1_SPECS)
