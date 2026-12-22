"""The `ingest.*` keys that phase P2 of milestone M1 reads (M1 P2 Task 9; spec 12 section 5.3,
CFG-060, CFG-061, CFG-102, CFG-103, CFG-116).

Every expectation is parsed from spec 12 (section 5.3's rows, section 6.1's restrictive table,
section 13's milestone table) and from the owner tables (spec 03 section 20, spec 15 section
20), so the registry and the specs cannot drift.
"""

from __future__ import annotations

import ast
import json
import re
from collections.abc import Callable
from pathlib import Path

import pytest

from retrellysrag import __version__
from retrellysrag.config.corpus_layer import check_corpus_write, corpus_layer, corpus_notices
from retrellysrag.config.keys import canonical_key
from retrellysrag.config.keys_ingest import INGEST_SPECS
from retrellysrag.config.keys_m1 import M1_SPECS
from retrellysrag.config.registry import Derived, KeyRegistry, KeySpec, default_registry
from retrellysrag.config.resolver import ConfigSnapshot
from retrellysrag.config.service import ConfigService
from retrellysrag.config.userfile import parse_user_bytes
from retrellysrag.model.errors import RagError
from retrellysrag.model.notices import NoticeLog
from retrellysrag.model.records import CorpusMeta
from tests.config.test_keys_m1 import expected_takes_effect, takes_effect_table
from tests.support import repo_parse
from tests.support.config_fixtures import write_config
from tests.support.spec_tables import (
    CONFIG_SPEC,
    P2_INGEST_KEYS,
    REPO_ROOT,
    SPECS,
    code_names,
    ingest_format_ids,
    section_lines,
)

DATA_SPEC = SPECS / "01-data-model-and-provenance.md"
INGEST_SPEC = SPECS / "03-ingestion.md"
SECURITY_SPEC = SPECS / "15-security-and-privacy.md"

# Spec 12 section 13, row M7: "Layout, OCR (except `ingest.ocr.min_chars_per_page`, M1), watch
# and schedule keys enter the registry" (the plan's Task 9: "layout, the other OCR keys, watch,
# schedule").
M7_KEYS = frozenset(
    {
        "ingest.layout.enabled",
        "ingest.layout.formats",
        "ingest.layout.max_pages_per_file",
        "ingest.ocr.engine",
        "ingest.ocr.min_confidence",
        "ingest.watch.enabled",
        "ingest.watch.debounce_ms",
        "ingest.watch.reconcile_minutes",
        "ingest.watch.poll_seconds",
        "ingest.schedule.interval_minutes",
    }
)
# P1 registered these (`keys_m1`), from spec 01 section 14.
P1_INGEST_KEYS = frozenset(s.key for s in M1_SPECS if s.key.startswith("ingest."))

KB = 1024
GIB = KB**3

# --- reading the spec tables ------------------------------------------------------------------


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


def _key_names(cell: str) -> list[str]:
    """The keys of a row's first cell. A `.x` name takes the prefix of the name before it; a
    `.a.b` name whose first segment ends that prefix (`.rules.extra` after
    `ingest.secrets.rules.disabled`) replaces it."""
    names: list[str] = []
    prefix = ""
    for name in code_names(cell.split(" (")[0]):
        if name.startswith("."):
            relative = name[1:]
            first = relative.split(".")[0]
            base = (
                prefix[: -len(first) - 1]
                if "." in relative and prefix.endswith(first + ".")
                else prefix
            )
            names.append(base + relative)
        else:
            names.append(name)
            prefix = name.rsplit(".", 1)[0] + "."
    return names


def _type_of(text: str) -> tuple[str, tuple[str, ...] | None]:
    text = text.strip()
    if text.startswith("enum"):
        return "enum", tuple(code_names(text))
    if text.startswith("list"):
        return "list", None
    if text == "float":
        return "number", None
    if text == "integer":
        return "int", None
    return text, None


def _per_key(cell: str, count: int) -> list[str]:
    """One piece of a cell per key: split on `;`, else on top-level commas; a cell that holds
    one piece for several keys is repeated."""
    if cell.startswith("enum") and ";" not in cell:
        parts = [cell]
    elif ";" in cell:
        parts = [p.strip() for p in cell.split(";")]
    else:
        parts = _split_top(cell)
    return parts * count if len(parts) == 1 else parts


_NOT_READ = object()


def _value(text: str) -> object:
    """A default cell piece as a value, or `_NOT_READ` when the piece is prose (`unset`, a
    reference to another requirement) that each key's own check covers."""
    text = re.sub(r"`\[(?:LIT|CAL)\]`", "", text)
    text = re.sub(r"\([^)]*\)", "", text).strip()
    if text == "empty":
        return []
    if text in ("true", "false"):
        return text == "true"
    if re.fullmatch(r"-?\d+", text):
        return int(text)
    if re.fullmatch(r"-?\d+\.\d+", text):
        return float(text)
    unit = re.fullmatch(r"(\d+) (MiB|GiB)", text)
    if unit:
        return int(unit[1]) * KB ** {"MiB": 2, "GiB": 3}[unit[2]]
    if re.fullmatch(r"`[^`]+`", text) and "[" not in text:
        return text.strip("`")
    return _NOT_READ


@repo_parse.cached_on(CONFIG_SPEC)
def spec_12_rows() -> dict[str, dict[str, object]]:
    """Every key row of section 5.3: type, enum values, default piece, layers, class, aq."""
    rows: dict[str, dict[str, object]] = {}
    for line in section_lines(CONFIG_SPEC, "### 5.3 "):
        if not line.startswith("| `"):
            continue
        cells = _cells(line)
        keys = _key_names(cells[0])
        types = _per_key(cells[1], len(keys))
        defaults = _per_key(cells[2], len(keys))
        assert len(types) == len(keys) == len(defaults), line
        layers = set(re.findall(r"\b[UCPQ]\b", cells[3].split("(")[0]))
        for key, type_cell, default_cell in zip(keys, types, defaults, strict=True):
            type_, enum = _type_of(type_cell)
            rows[key] = {
                "type": type_,
                "enum": enum,
                "default": _value(default_cell),
                "default_text": default_cell,
                "layers": layers,
                "class": cells[4].split()[0],
                "aq": cells[5],
            }
    return rows


def _ing_017_excludes() -> list[str]:
    for line in section_lines(INGEST_SPEC, "## 3. ") + section_lines(INGEST_SPEC, "## 2. "):
        if line.startswith("| ING-017 |"):
            head = line.split("The last six")[0]
            return code_names(head.split("`ingest.ignore.default_excludes`:")[1])
    raise AssertionError("ING-017 not found")


def _expected_default(key: str, row: dict[str, object]) -> object:
    """The default a row states; the rows whose cell is prose are read from their owner text."""
    if row["default"] is not _NOT_READ:
        return row["default"]
    if key == "ingest.ignore.default_excludes":
        return _ing_017_excludes()  # "ING-017"
    raise AssertionError(f"{key}: default cell {row['default_text']!r} is not read")


# Rows whose default is a derived rule (CFG-014), by the rule text the row states.
DERIVED_ROWS = {
    "ingest.url.user_agent": "RetrellysRAG/<version>",
    "ingest.chunk.tokenizer": "embedder's at creation",
    "ingest.parsers.<format_id>": "unset",  # no pin: the registry's choice (ING-102)
}


def expected_keys() -> set[str]:
    return set(spec_12_rows()) - M7_KEYS - P1_INGEST_KEYS


def _letter(layer: str) -> str:
    return {"user": "U", "corpus": "C", "project": "P", "call": "Q"}[layer]


class _NoValues:
    def get(self, key: str) -> object:
        return None


# --- the tests --------------------------------------------------------------------------------


def test_spec_12_parse_is_not_vacuous__CFG_060() -> None:
    rows = spec_12_rows()
    assert rows["ingest.limits.max_file_bytes"]["default"] == 104857600
    assert rows["ingest.url.min_refetch_minutes"]["default"] == 60
    assert rows["ingest.sync.on_removed"]["enum"] == ("remove", "report")
    assert rows["ingest.sync.max_removed_fraction"]["type"] == "number"
    assert rows["ingest.refresh.startup_check_budget_ms"]["default"] == 1500
    assert rows["ingest.schedule.interval_minutes"]["default"] == 0
    assert rows["ingest.special.ocr"]["enum"] == ("auto", "off", "force")
    assert rows["ingest.special.formulas"]["enum"] == ("auto", "on", "off")
    assert rows["ingest.secrets.entropy.base64_min"]["default"] == 4.0
    assert rows["ingest.originals.warn_bytes"]["default"] == 10 * GIB
    assert rows["ingest.url.allow_private"]["layers"] == {"U"}
    assert rows["ingest.chunk.tokenizer"]["layers"] == {"C"}
    assert rows["ingest.secrets.mode"]["class"] == "S"
    assert len(rows) >= 70
    assert len(_ing_017_excludes()) == 14
    table = takes_effect_table()
    assert expected_takes_effect("ingest.chunk.target_tokens", table) == "job"


def test_ingest_keys_match_spec_12_table__CFG_060() -> None:
    rows = spec_12_rows()
    table = takes_effect_table()
    specs = {s.key: s for s in INGEST_SPECS}
    assert len(specs) == len(INGEST_SPECS)  # each key once
    # Every key of section 5.3 that section 13 places in M1 is registered, and no other:
    # the M7 keys (layout, the other OCR keys, watch, schedule) are not.
    assert set(specs) == expected_keys()
    assert not set(specs) & M7_KEYS
    assert set(specs) == P2_INGEST_KEYS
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
        if key in DERIVED_ROWS:
            assert isinstance(spec.default, Derived), key
            assert spec.default.rule == DERIVED_ROWS[key], key
            assert spec.basis == "none", key
            continue
        assert not isinstance(spec.default, Derived), key
        want = _expected_default(key, row)
        assert spec.default == want, key
        assert type(spec.default) is type(want), key
        if spec.type in ("int", "number"):
            assert spec.basis == "CAL", key  # "A default shown without a mark is [CAL]"
        else:
            assert spec.basis == "none", key

    registry = default_registry()
    names = [s.key for s in registry.keys()]
    assert len(names) == len(set(names))
    assert set(specs) <= set(names)


def test_derived_defaults_of_the_ingest_keys__CFG_014() -> None:
    specs = {s.key: s for s in INGEST_SPECS}
    agent = specs["ingest.url.user_agent"].default
    assert isinstance(agent, Derived)
    assert agent.compute(_NoValues()) == f"RetrellysRAG/{__version__}"
    registry = default_registry()
    assert registry.default_for("ingest.url.user_agent", _NoValues()) == (
        f"RetrellysRAG/{__version__}",
        "derived",
    )
    # A user value replaces it.
    assert registry.validate("ingest.url.user_agent", "mybot/1", "user") == "mybot/1"
    # MOD-075: a corpus whose tokenizer file is not on disk has the `chars4` counter; the
    # derived rule of this key answers with it until spec 09's embedder profile exists (P3).
    tokenizer = specs["ingest.chunk.tokenizer"].default
    assert isinstance(tokenizer, Derived) and tokenizer.compute(_NoValues()) == "chars4"


def test_m7_keys_are_not_registered__CFG_060() -> None:
    names = {s.key for s in default_registry().keys()}
    assert not names & M7_KEYS
    assert "ingest.ocr.min_chars_per_page" in names  # M1 (CH-047)
    # The milestone row the exclusion is read from says so.
    row = next(line for line in section_lines(CONFIG_SPEC, "## 13. ") if line.startswith("| M7 |"))
    for phrase in ("Layout, OCR", "ingest.ocr.min_chars_per_page", "watch and schedule"):
        assert phrase in row, phrase
    m1 = next(line for line in section_lines(CONFIG_SPEC, "## 13. ") if line.startswith("| M1 |"))
    assert "`ingest.*` except the M7 keys" in m1


def _owner_rows(path: Path, heading: str = "## 20. ") -> dict[str, tuple[str, str, str]]:
    """Type piece, default piece and whole default cell per key of an owner's `## 20` table."""
    rows: dict[str, tuple[str, str, str]] = {}
    for line in section_lines(path, heading):
        if not line.startswith("| `"):
            continue
        cells = _cells(line)
        keys = _key_names(cells[0])
        if not keys or not keys[0].startswith("ingest."):
            continue
        type_cell = cells[1]
        if re.fullmatch(r"`[^`]+`(, `[^`]+`)+", type_cell):  # an enumeration written bare
            type_cell = "enum " + type_cell
        types = _per_key(type_cell, len(keys))
        defaults = _per_key(cells[2], len(keys))
        for key, type_, default in zip(keys, types, defaults, strict=True):
            rows[key] = (type_, default, cells[2])
    return rows


def test_ingest_keys_match_owner_tables__CFG_061() -> None:
    """The owner decides name, type and default (CFG-061): spec 03 section 20 and spec 15
    section 20, for every key that table states in a form this check can read."""
    owners = {
        **_owner_rows(DATA_SPEC, "## 14. "),
        **_owner_rows(INGEST_SPEC),
        **_owner_rows(SECURITY_SPEC),
    }
    checked = 0
    for spec in INGEST_SPECS:
        type_text, default_text, cell_text = owners.get(spec.key, (None, None, None))
        if type_text is None:
            continue  # a key no owner table lists (the check below counts what it read)
        type_, enum = _type_of(type_text)
        assert spec.type == type_, spec.key
        if enum is not None:
            assert spec.enum == enum, spec.key
        value = _value(default_text)
        if value is not _NOT_READ and not isinstance(spec.default, Derived):
            assert spec.default == value, spec.key
            assert type(spec.default) is type(value), spec.key
            checked += 1
        if spec.type in ("int", "number"):
            # The label stands on the cell (spec 15 writes "20, 4.0, 3.0 `[CAL]`" for three keys).
            labelled = "`[CAL]`" in cell_text or "`[LIT]`" in cell_text
            assert labelled or spec.key == "ingest.parse_workers", f"{spec.key}: no label"
    assert checked >= 40, checked


# Spec 03 section 20: "at least 1" (CH-097).
AT_LEAST_ONE = frozenset({"ingest.chunk.target_tokens", "ingest.tables.wide_columns"})


def test_ingest_key_ranges__CFG_102() -> None:
    """CFG-102: counts, sizes and durations are at least 0; fractions are 0 to 1. The owner
    states no other bound, so none is registered, except the two keys spec 03 sets at least 1
    and the cross-key rules of CFG-103 (checked apart, below)."""
    registry = default_registry()
    fractions = {"ingest.sync.max_removed_fraction", "ingest.code.max_error_fraction"}
    checked = 0
    for spec in INGEST_SPECS:
        if spec.type not in ("int", "number"):
            continue
        checked += 1
        layer = "corpus" if "corpus" in spec.layers else "user"
        low = 1 if spec.key in AT_LEAST_ONE else 0
        assert spec.minimum == low, spec.key
        assert spec.maximum == (1 if spec.key in fractions else None), spec.key
        with pytest.raises(RagError) as exc:
            registry.validate(spec.key, low - 1, layer, cross_key=False)
        assert exc.value.code == "CFG_VALUE_INVALID", spec.key
        assert registry.validate(spec.key, low, layer, cross_key=False) == low, spec.key
        if spec.key in fractions:
            assert registry.validate(spec.key, 1, layer) == 1
            with pytest.raises(RagError):
                registry.validate(spec.key, 1.5, layer)
        elif spec.type == "int":
            with pytest.raises(RagError):
                registry.validate(spec.key, 0.5, layer)  # a fractional value for an integer
    assert checked >= 30
    # An enumeration refuses a value outside it, and every ingest enum is exact.
    for key, bad in (
        ("ingest.sync.on_removed", "delete"),
        ("ingest.special.ocr", "on"),
        ("ingest.special.formulas", "force"),
        ("ingest.chunk.sentence_splitter", "spacy"),
        ("ingest.secrets.mode", "block"),
        ("ingest.injection.mode", "mask"),
    ):
        with pytest.raises(RagError) as exc:
            registry.validate(key, bad, "user")
        assert exc.value.code == "CFG_VALUE_INVALID", key


def test_layers_and_writers_of_the_ingest_keys__CFG_002() -> None:
    registry = default_registry()
    # `ingest.sources` is a corpus key only; the user layer refuses it.
    assert registry.validate("ingest.sources", [], "corpus") == []
    with pytest.raises(RagError) as exc:
        registry.validate("ingest.sources", [], "user")
    assert exc.value.code == "CFG_KEY_NOT_WRITABLE"
    # `ingest.url.allow_private` is read from user configuration only (spec 15 section 20).
    assert registry.validate("ingest.url.allow_private", True, "user") is True
    with pytest.raises(RagError) as exc:
        registry.validate("ingest.url.allow_private", True, "corpus")
    assert exc.value.code == "CFG_KEY_NOT_WRITABLE"
    # A user-only key of class A refuses the corpus layer.
    with pytest.raises(RagError):
        registry.validate("ingest.originals.warn_bytes", 1, "corpus")
    assert registry.validate("ingest.chunk.target_tokens", 400, "corpus") == 400
    # No key of the section is writable in the project or call layers.
    for spec in INGEST_SPECS:
        assert not spec.layers & {"project", "call"}, spec.key


def test_overlap_tokens_at_most_ten_percent_of_target__CFG_103(data_home: Path) -> None:
    key_o, key_t = "ingest.chunk.overlap_tokens", "ingest.chunk.target_tokens"
    registry = default_registry()
    # The row's own defaults: target 350, overlap 0.
    assert registry.default_for(key_t, _NoValues())[0] == 350
    data_home.mkdir(parents=True)
    path = data_home / "config.toml"
    svc = ConfigService(path, registry, NoticeLog())
    # At write: 40 is above 10 % of 350 and is refused with nothing written.
    with pytest.raises(RagError) as exc:
        svc.write_user(key_o, 40, actor="t")
    assert exc.value.code == "CFG_VALUE_INVALID" and exc.value.retryable is False
    assert "ingest.chunk.overlap_tokens" in str((exc.value.detail or {})["expected"])
    assert not path.exists()
    with pytest.raises(RagError):
        registry.validate(key_o, 36, "user")  # one above 10 %
    # The boundary is allowed: exactly 10 % of 350.
    svc.write_user(key_o, 35, actor="t")
    assert svc.snapshot().get(key_o) == 35
    # Lowering the target below the rule is refused, on the value the write would produce.
    with pytest.raises(RagError) as exc:
        svc.write_user(key_t, 349, actor="t")
    assert exc.value.code == "CFG_VALUE_INVALID"
    assert svc.snapshot().get(key_t) == 350
    svc.write_user("ingest.chunk.max_tokens", 1000, actor="t")  # room for a larger target
    svc.write_user(key_t, 700, actor="t")
    svc.write_user(key_o, 70, actor="t")
    # A corpus-layer write is checked on the same rule (CFG-103 reads the effective view).
    with pytest.raises(RagError):
        registry.validate(key_o, 80, "corpus", view=svc.snapshot())


def test_overlap_rule_at_load_ignores_both_keys__CFG_103(data_home: Path) -> None:
    key_o, key_t = "ingest.chunk.overlap_tokens", "ingest.chunk.target_tokens"
    write_config(
        data_home,
        "[ingest.chunk]\ntarget_tokens = 350\noverlap_tokens = 40\n"
        "[data.jobs]\nretention_days = 7\n",
    )
    svc = ConfigService(data_home / "config.toml", default_registry(), NoticeLog())
    snap = svc.snapshot()
    # Both keys of the broken pair are ignored; the defaults supply them; the unrelated key
    # of the layer is applied.
    assert (snap.get(key_t), snap.get(key_o)) == (350, 0)
    assert snap.source(key_t) == "default" and snap.source(key_o) == "default"
    assert snap.get("data.jobs.retention_days") == 7
    found = {(i.key, i.layer, i.reason) for i in snap.user_layer.ignored}
    assert found == {(k, "user", "invalid_value") for k in (key_t, key_o)}
    # A pair that holds is applied.
    write_config(data_home, "[ingest.chunk]\ntarget_tokens = 350\noverlap_tokens = 35\n")
    snap = ConfigService(data_home / "config.toml", default_registry(), NoticeLog()).snapshot()
    assert (snap.get(key_t), snap.get(key_o)) == (350, 35)
    assert snap.user_layer.ignored == ()


TARGET, MAXIMUM, MINIMUM = (
    "ingest.chunk.target_tokens",
    "ingest.chunk.max_tokens",
    "ingest.chunk.min_tokens",
)
_META = CorpusMeta(
    corpus_uid="0190a000-0000-7000-8000-000000000001",
    corpus_id="alpha",
    schema_version=2,
    min_compatible_version=1,
    created_at="2026-12-01T00:00:00.000Z",
)


def _corpus(rows: list[tuple[str, str]]) -> object:
    return corpus_layer(rows, corpus_id="alpha", meta=_META, registry=default_registry(), log=False)


def test_chunk_sizes_at_least_one__ING_204(data_home: Path) -> None:
    # `target_tokens` and `wide_columns` are at least 1 (ING-204), on their own key's check and
    # through the file write path; at load a 0 is ignored as CFG-110 says.
    registry = default_registry()
    for key in AT_LEAST_ONE:
        with pytest.raises(RagError) as exc:
            registry.validate(key, 0, "corpus", cross_key=False)
        assert exc.value.code == "CFG_VALUE_INVALID", key
        assert registry.validate(key, 1, "corpus", cross_key=False) == 1, key
    data_home.mkdir(parents=True)
    path = data_home / "config.toml"
    svc = ConfigService(path, registry, NoticeLog())
    svc.write_user("ingest.tables.wide_columns", 1, actor="t")
    before = path.read_bytes()
    for key in AT_LEAST_ONE:
        with pytest.raises(RagError) as exc:
            svc.write_user(key, 0, actor="t")
        assert exc.value.code == "CFG_VALUE_INVALID", key
        assert path.read_bytes() == before, key
    write_config(data_home, "[ingest.tables]\nwide_columns = 0\n")
    snap = ConfigService(path, registry, NoticeLog()).snapshot()
    assert (snap.get("ingest.tables.wide_columns"), snap.source("ingest.tables.wide_columns")) == (
        12,
        "default",
    )


def test_chunk_size_bounds_and_cross_key_rule__ING_204(data_home: Path) -> None:
    """`min_tokens` <= `target_tokens` <= `max_tokens` (ING-204, CFG-103): a write of any of the
    three that breaks it is refused with `CFG_VALUE_INVALID` and the file is unchanged; at load,
    the values of all three from the highest layer that sets any of them are ignored, and the
    check repeats with the next layer down until the rule holds."""
    registry = default_registry()
    data_home.mkdir(parents=True)
    path = data_home / "config.toml"
    svc = ConfigService(path, registry, NoticeLog())
    svc.write_user("data.jobs.retention_days", 7, actor="t")
    before = path.read_bytes()
    # Each key written alone so that the rule breaks against the defaults (60, 350, 512): a
    # target of 600 above the maximum, a minimum above the target, a maximum below it.
    for key, value in ((TARGET, 600), (MINIMUM, 351), (MAXIMUM, 349)):
        with pytest.raises(RagError) as exc:
            svc.write_user(key, value, actor="t")
        assert exc.value.code == "CFG_VALUE_INVALID" and exc.value.retryable is False, key
        expected = str((exc.value.detail or {})["expected"])
        assert MINIMUM in expected and TARGET in expected and MAXIMUM in expected, key
        assert path.read_bytes() == before, key
    # The bounds are inclusive: a triple with minimum = target = maximum is accepted.
    svc.write_user(MINIMUM, 350, actor="t")
    svc.write_user(MAXIMUM, 350, actor="t")
    snap = svc.snapshot()
    assert (snap.get(MINIMUM), snap.get(TARGET), snap.get(MAXIMUM)) == (350, 350, 350)
    # A corpus-layer write is checked on the effective values it would produce.
    defaults = ConfigSnapshot(registry, parse_user_bytes(b"", registry))
    with pytest.raises(RagError) as exc:
        check_corpus_write(TARGET, "600", registry=registry, effective=defaults)
    assert exc.value.code == "CFG_VALUE_INVALID"
    assert check_corpus_write(TARGET, "512", registry=registry, effective=defaults)[1] == "512"

    # At load, user layer alone: target 600 against the default maximum breaks the rule, so the
    # layer's values of the three keys (target and its valid minimum) are ignored and the
    # defaults supply all three; an unrelated key of the layer still applies.
    write_config(
        data_home,
        "[ingest.chunk]\ntarget_tokens = 600\nmin_tokens = 100\n[data.jobs]\nretention_days = 7\n",
    )
    snap = ConfigService(path, registry, NoticeLog()).snapshot()
    assert [(snap.get(k), snap.source(k)) for k in (MINIMUM, TARGET, MAXIMUM)] == [
        (60, "default"),
        (350, "default"),
        (512, "default"),
    ]
    assert snap.get("data.jobs.retention_days") == 7
    found = {(i.key, i.layer, i.reason) for i in snap.user_layer.ignored}
    assert found == {(TARGET, "user", "invalid_value"), (MINIMUM, "user", "invalid_value")}

    # A corpus layer setting only `max_tokens` below the user layer's target: its maximum is
    # ignored with one notice, and the user layer's values apply.
    user = ConfigSnapshot(
        registry, parse_user_bytes(b"[ingest.chunk]\ntarget_tokens = 400\n", registry)
    )
    layered = user.with_corpus(_corpus([(MAXIMUM, "300")]))  # type: ignore[arg-type]
    assert (layered.get(TARGET), layered.source(TARGET)) == (400, "user")
    assert (layered.get(MAXIMUM), layered.source(MAXIMUM)) == (512, "default")
    notices = corpus_notices(layered.corpus_layer, corpus_id="alpha")  # type: ignore[arg-type]
    assert [(n.code, n.corpus) for n in notices] == [("CFG_KEY_IGNORED", "alpha")]
    assert "invalid_value" in notices[0].message and "max_tokens" in notices[0].message
    # When the user layer breaks the rule too (target 600 against the default maximum), its
    # values are ignored in turn: the corpus maximum of 300 is then checked against the
    # default target of 350, breaks it, and the defaults apply to all three.
    user = ConfigSnapshot(
        registry, parse_user_bytes(b"[ingest.chunk]\ntarget_tokens = 600\n", registry)
    )
    layered = user.with_corpus(_corpus([(MAXIMUM, "300")]))  # type: ignore[arg-type]
    assert [(layered.get(k), layered.source(k)) for k in (MINIMUM, TARGET, MAXIMUM)] == [
        (60, "default"),
        (350, "default"),
        (512, "default"),
    ]
    assert {(i.key, i.layer) for i in layered.user_layer.ignored} == {(TARGET, "user")}
    assert {(i.key, i.layer) for i in layered.corpus_layer.ignored} == {(MAXIMUM, "corpus")}
    # A corpus triple that keeps the rule applies over the user layer.
    ok = user.with_corpus(_corpus([(TARGET, "600"), (MAXIMUM, "800")]))  # type: ignore[arg-type]
    assert (ok.get(TARGET), ok.get(MAXIMUM)) == (600, 800)


# --- U14-R1: every cross-key rule holds at once after a load -----------------------------------

OVERLAP = "ingest.chunk.overlap_tokens"


def _rules_hold(snap: ConfigSnapshot) -> list[str]:
    """The cross-key rules the effective values break (none after any load, CFG-103)."""
    return [rule.expected for rule in default_registry().rules() if not rule.holds(snap)]


def _chunk_settings(snap: ConfigSnapshot) -> object:
    from retrellysrag.ingest.drafts import ChunkSettings

    return ChunkSettings(
        target=snap.get(TARGET),  # type: ignore[arg-type]
        maximum=snap.get(MAXIMUM),  # type: ignore[arg-type]
        minimum=snap.get(MINIMUM),  # type: ignore[arg-type]
        overlap=snap.get(OVERLAP),  # type: ignore[arg-type]
    )


def _ignored_rows(layer: object) -> list[tuple[str, str, str]]:
    return sorted((i.key, i.layer, i.reason) for i in layer.ignored)  # type: ignore[attr-defined]


def test_size_rule_drop_rechecks_the_overlap_rule_in_the_user_file__ING_204__CFG_103(
    data_home: Path,
) -> None:
    """U14-R1, probe (1): `target_tokens = 600` breaks the size rule, so the default target of
    350 applies; the overlap of 55 the overlap rule accepted against 600 is above 10 % of 350,
    so it is ignored too. Each key gives one `CFG_KEY_IGNORED`, reason `invalid_value`."""
    registry = default_registry()
    write_config(
        data_home,
        "[ingest.chunk]\ntarget_tokens = 600\noverlap_tokens = 55\n"
        "[data.jobs]\nretention_days = 7\n",
    )
    svc = ConfigService(data_home / "config.toml", registry, NoticeLog())
    snap = svc.snapshot()
    assert [(snap.get(k), snap.source(k)) for k in (TARGET, OVERLAP)] == [
        (350, "default"),
        (0, "default"),
    ]
    assert snap.get("data.jobs.retention_days") == 7
    assert _ignored_rows(snap.user_layer) == [
        (OVERLAP, "user", "invalid_value"),
        (TARGET, "user", "invalid_value"),
    ]
    notices = svc.pending_notices()
    named = sorted(n.key_extra or "" for n in notices if n.code == "CFG_KEY_IGNORED")
    assert named == [f"{OVERLAP}|user", f"{TARGET}|user"]
    assert all("invalid_value" in n.message for n in notices)
    assert _rules_hold(snap) == []
    _chunk_settings(snap)
    # An overlap the file sets alone is checked against the default target below it.
    loaded = parse_user_bytes(b"[ingest.chunk]\noverlap_tokens = 36\n", registry)
    assert OVERLAP not in loaded.values
    assert _ignored_rows(loaded) == [(OVERLAP, "user", "invalid_value")]
    loaded = parse_user_bytes(b"[ingest.chunk]\noverlap_tokens = 35\n", registry)
    assert loaded.values == {OVERLAP: 35} and loaded.ignored == ()


def test_size_rule_drop_rechecks_the_overlap_rule_in_the_corpus_layer__ING_204__CFG_103() -> None:
    """U14-R1, probes (1) and (2) in the corpus layer. (2): the user layer sets target 20 and
    minimum 10 (valid); the corpus layer sets target 1000 and overlap 100 (10 %, valid). The size
    rule drops the corpus target, so the effective target is the user's 20, and the overlap of
    100 must be dropped too: every document would otherwise fail `ChunkSettings`."""
    registry = default_registry()
    empty = ConfigSnapshot(registry, parse_user_bytes(b"", registry))
    # The defaults keep every rule.
    assert _rules_hold(empty) == []
    _chunk_settings(empty)
    # Probe (1) in a corpus layer over an empty user file.
    layered = empty.with_corpus(_corpus([(TARGET, "600"), (OVERLAP, "55")]))  # type: ignore[arg-type]
    assert [(layered.get(k), layered.source(k)) for k in (TARGET, OVERLAP)] == [
        (350, "default"),
        (0, "default"),
    ]
    assert _ignored_rows(layered.corpus_layer) == [
        (OVERLAP, "corpus", "invalid_value"),
        (TARGET, "corpus", "invalid_value"),
    ]
    assert _rules_hold(layered) == []
    # Probe (2).
    user = ConfigSnapshot(
        registry,
        parse_user_bytes(b"[ingest.chunk]\ntarget_tokens = 20\nmin_tokens = 10\n", registry),
    )
    assert user.user_layer.ignored == () and _rules_hold(user) == []
    layered = user.with_corpus(_corpus([(TARGET, "1000"), (OVERLAP, "100")]))  # type: ignore[arg-type]
    got = [(layered.get(k), layered.source(k)) for k in (TARGET, MAXIMUM, MINIMUM, OVERLAP)]
    assert got == [(20, "user"), (512, "default"), (10, "user"), (0, "default")]
    assert _ignored_rows(layered.corpus_layer) == [
        (OVERLAP, "corpus", "invalid_value"),
        (TARGET, "corpus", "invalid_value"),
    ]
    notices = corpus_notices(layered.corpus_layer, corpus_id="alpha")  # type: ignore[arg-type]
    assert sorted(n.key_extra or "" for n in notices) == [f"{OVERLAP}|corpus", f"{TARGET}|corpus"]
    assert _rules_hold(layered) == []
    _chunk_settings(layered)
    # An overlap the corpus layer sets alone is checked against the target a lower layer gives.
    user = ConfigSnapshot(
        registry, parse_user_bytes(b"[ingest.chunk]\ntarget_tokens = 400\n", registry)
    )
    ok = user.with_corpus(_corpus([(OVERLAP, "40")]))  # type: ignore[arg-type]
    assert (ok.get(OVERLAP), ok.source(OVERLAP), ok.corpus_layer.ignored) == (40, "corpus", ())  # type: ignore[union-attr]
    bad = user.with_corpus(_corpus([(OVERLAP, "41")]))  # type: ignore[arg-type]
    assert (bad.get(OVERLAP), bad.source(OVERLAP)) == (0, "default")
    assert _ignored_rows(bad.corpus_layer) == [(OVERLAP, "corpus", "invalid_value")]


_GRID: dict[str, tuple[str | None, ...]] = {
    TARGET: (None, "20", "400", "600"),
    OVERLAP: (None, "40", "100"),
    MAXIMUM: (None, "300"),
    MINIMUM: (None, "10", "380"),
}


def _layerings() -> list[tuple[tuple[str, str], ...]]:
    import itertools

    keys = list(_GRID)
    out = []
    for combo in itertools.product(*(_GRID[k] for k in keys)):
        out.append(tuple((k, v) for k, v in zip(keys, combo, strict=True) if v is not None))
    return out


def test_every_cross_key_rule_holds_on_each_small_layering__ING_204__CFG_103() -> None:
    """The invariant of U14-R1 over a grid of the four chunk keys in the user and corpus layers:
    after loading, every rule holds at once, the effective values build `ChunkSettings`, and a
    key is ignored at most once per layer, each as `invalid_value`."""
    registry = default_registry()
    layerings = _layerings()
    users = []
    for rows in layerings:
        toml = "[ingest.chunk]\n" + "".join(f"{k.rsplit('.', 1)[1]} = {v}\n" for k, v in rows)
        loaded = parse_user_bytes(toml.encode("utf-8"), registry)
        keys = [i.key for i in loaded.ignored]
        assert len(keys) == len(set(keys)) and {i.reason for i in loaded.ignored} <= {
            "invalid_value"
        }, rows
        snap = ConfigSnapshot(registry, loaded)
        assert _rules_hold(snap) == [], rows
        users.append(snap)
    # Each user file that keeps some of its values, under every corpus layering.
    for user in (u for u in users if u.user_layer.values):
        for rows in layerings[::3]:
            layered = user.with_corpus(_corpus(list(rows)))  # type: ignore[arg-type]
            keys = [i.key for i in layered.corpus_layer.ignored]  # type: ignore[union-attr]
            assert len(keys) == len(set(keys)), rows
            assert _rules_hold(layered) == [], (dict(user.user_layer.values), rows)
            _chunk_settings(layered)


def test_user_write_refused_when_a_dropped_key_breaks_another_rule__ING_204__CFG_103(
    data_home: Path,
) -> None:
    """The write path (CFG-251 step 5) checks the file the write would produce as a load does:
    with `target_tokens = 600` in the file (ignored, so the target is the default 350), an
    overlap of 55 would be ignored at the next load, so its write is refused and the file is
    unchanged; an overlap within 10 % of 350 is written."""
    registry = default_registry()
    path = write_config(data_home, "[ingest.chunk]\ntarget_tokens = 600\n")
    before = path.read_bytes()
    svc = ConfigService(path, registry, NoticeLog())
    with pytest.raises(RagError) as exc:
        svc.write_user(OVERLAP, 55, actor="t")
    assert exc.value.code == "CFG_VALUE_INVALID"
    assert OVERLAP in str((exc.value.detail or {})["expected"])
    assert path.read_bytes() == before
    svc.write_user(OVERLAP, 35, actor="t")
    snap = svc.snapshot()
    assert (snap.get(OVERLAP), snap.get(TARGET)) == (35, 350)
    assert _rules_hold(snap) == []


# --- U14-S2: the values a load keeps do not depend on the rules' order --------------------------


def _reverse_rules(monkeypatch: pytest.MonkeyPatch) -> None:
    """Every registry lists its cross-key rules in reverse order while the test runs."""
    forward = KeyRegistry.rules
    monkeypatch.setattr(KeyRegistry, "rules", lambda self: list(reversed(forward(self))))


def test_rules_broken_on_one_view_drop_their_keys_together__ING_204__CFG_103(
    data_home: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """U14-S2, case (a): a layer with target 100, overlap 20 and minimum 200 breaks both rules on
    the values the load read (20 is above 10 % of 100; 200 is above 100). Each pass checks every
    rule on the same view, so the keys of both rules are ignored together and the defaults
    apply, whichever rule is registered first; each key gives one `CFG_KEY_IGNORED`. With an
    overlap of 5 only the size rule breaks, and the overlap applies against the default
    target."""
    registry = default_registry()
    both = "[ingest.chunk]\ntarget_tokens = 100\noverlap_tokens = 20\nmin_tokens = 200\n"
    size_only = "[ingest.chunk]\ntarget_tokens = 100\noverlap_tokens = 5\nmin_tokens = 200\n"
    defaults = [(60, "default"), (350, "default"), (512, "default"), (0, "default")]
    order = (MINIMUM, TARGET, MAXIMUM, OVERLAP)
    forward_keys = [r.keys for r in registry.rules()]
    for reverse in (False, True):
        with monkeypatch.context() as patch:
            if reverse:
                _reverse_rules(patch)
                assert [r.keys for r in registry.rules()] == forward_keys[::-1]
            # The user file, through the service's load and its notices.
            write_config(data_home, both)
            svc = ConfigService(data_home / "config.toml", registry, NoticeLog())
            snap = svc.snapshot()
            assert [(snap.get(k), snap.source(k)) for k in order] == defaults, reverse
            assert _ignored_rows(snap.user_layer) == [
                (MINIMUM, "user", "invalid_value"),
                (OVERLAP, "user", "invalid_value"),
                (TARGET, "user", "invalid_value"),
            ], reverse
            named = sorted(n.key_extra or "" for n in svc.pending_notices())
            assert named == [f"{MINIMUM}|user", f"{OVERLAP}|user", f"{TARGET}|user"], reverse
            loaded = parse_user_bytes(size_only.encode("utf-8"), registry)
            assert loaded.values == {OVERLAP: 5}, reverse
            assert _ignored_rows(loaded) == [
                (MINIMUM, "user", "invalid_value"),
                (TARGET, "user", "invalid_value"),
            ], reverse
            # The same rows in a corpus layer over an empty user file.
            empty = ConfigSnapshot(registry, parse_user_bytes(b"", registry))
            rows = [(TARGET, "100"), (OVERLAP, "20"), (MINIMUM, "200")]
            layered = empty.with_corpus(_corpus(rows))  # type: ignore[arg-type]
            assert [(layered.get(k), layered.source(k)) for k in order] == defaults, reverse
            notices = corpus_notices(layered.corpus_layer, corpus_id="alpha")  # type: ignore[arg-type]
            assert sorted(n.key_extra or "" for n in notices) == [
                f"{MINIMUM}|corpus",
                f"{OVERLAP}|corpus",
                f"{TARGET}|corpus",
            ], reverse
            rows = [(TARGET, "100"), (OVERLAP, "5"), (MINIMUM, "200")]
            layered = empty.with_corpus(_corpus(rows))  # type: ignore[arg-type]
            assert (layered.get(OVERLAP), layered.source(OVERLAP)) == (5, "corpus"), reverse
            assert _ignored_rows(layered.corpus_layer) == [
                (MINIMUM, "corpus", "invalid_value"),
                (TARGET, "corpus", "invalid_value"),
            ], reverse
    assert [r.keys for r in registry.rules()] == forward_keys  # the order is restored


def _grid_results() -> list[object]:
    """What every load of the FB-U14b grid keeps and ignores: each user file's values and
    ignored keys, and for each that keeps a value, each corpus layering's."""
    registry = default_registry()
    layerings = _layerings()
    out: list[object] = []
    users = []
    for rows in layerings:
        toml = "[ingest.chunk]\n" + "".join(f"{k.rsplit('.', 1)[1]} = {v}\n" for k, v in rows)
        loaded = parse_user_bytes(toml.encode("utf-8"), registry)
        out.append((rows, sorted(loaded.values.items()), loaded.ignored))
        users.append(ConfigSnapshot(registry, loaded))
    for user in (u for u in users if u.user_layer.values):
        for rows in layerings[::3]:
            layer = user.with_corpus(_corpus(list(rows))).corpus_layer  # type: ignore[arg-type]
            out.append((rows, sorted(layer.values.items()), layer.ignored))  # type: ignore[union-attr]
    return out


def test_load_results_do_not_depend_on_the_rules_order__ING_204__CFG_103(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """U14-S2, case (c): with every registry's cross-key rules listed in reverse order, each load
    of the FB-U14b grid keeps the same values and ignores the same keys, in the same order, in
    the user file and in the corpus layer."""
    registry = default_registry()
    forward_keys = [r.keys for r in registry.rules()]
    assert len(forward_keys) >= 2  # the overlap rule and the size rule share `target_tokens`
    forward = _grid_results()
    with monkeypatch.context() as patch:
        _reverse_rules(patch)
        assert [r.keys for r in registry.rules()] == forward_keys[::-1]
        reverse = _grid_results()
    assert [r.keys for r in registry.rules()] == forward_keys  # the order is restored
    differ = [(one, other) for one, other in zip(forward, reverse, strict=False) if one != other]
    assert differ[:1] == []
    assert len(forward) == len(reverse) > 72


def _refused(key: str, value: object, layer: str = "user") -> RagError:
    with pytest.raises(RagError) as exc:
        default_registry().validate(key, value, layer)  # type: ignore[arg-type]
    assert exc.value.code == "CFG_VALUE_INVALID", (key, value)
    assert exc.value.retryable is False
    return exc.value


MARK = "zzmarkerzz"


def test_pattern_key_help_names_the_rewrite_and_the_slow_forms__SEC_065__CFG_103() -> None:
    """The expectation a refusal carries is the key's help (SEC-065, CH-078): the rewrite that
    cures a refused regex, and the slow forms the check still accepts (U1-F17)."""
    bad = {
        "ingest.secrets.allowlist": [{"reason": "r", "regex": "(a+)+$"}],
        "ingest.secrets.rules.extra": [{"id": "x", "regex": "(a*)*"}],
    }
    for key, value in bad.items():
        expected = str(_refused(key, value).detail["expected"])
        assert "spell the group out or use a character class" in expected, key
        assert "\\w+_secretkey" in expected and ".*password" in expected, key
        assert "adjacent repeats over the same characters" in expected, key
        assert "degree" in expected, key
        assert "mild" not in expected, key


def test_pattern_keys_refuse_values_that_do_not_compile__CFG_103() -> None:
    registry = default_registry()
    # --- ingest.secrets.allowlist (SEC-063): `regex` is matched against the value ---------
    allow = "ingest.secrets.allowlist"
    ok = [{"reason": "fixture", "path_glob": "docs/*"}, {"reason": "r", "regex": "tok_[a-z]{8}"}]
    assert registry.validate(allow, ok, "user") == ok
    assert registry.validate(allow, ok, "corpus") == ok
    assert registry.validate(allow, [], "user") == []
    for bad in (
        [{"reason": "r", "regex": f"({MARK}"}],  # does not compile
        [{"reason": "r", "regex": "(a+)+$"}],  # a nested quantifier (SEC-065)
        [{"reason": "r"}],  # nothing to match: it would drop every finding
        [{"regex": "x"}],  # no reason
        [{"reason": "r", "regex": "x", "unknown": 1}],
        ["not a table"],
        [{"reason": "r", "value_sha256": "abc"}],  # not 64 hex characters
        # `re.compile` raises these two for a pattern past what the parser holds; the scan's
        # loader does not catch them, so the registry's check maps them to a refusal.
        [{"reason": "r", "regex": "(" * 5000}],  # RecursionError
        [{"reason": "r", "regex": "a{99999999999}"}],  # OverflowError
    ):
        err = _refused(allow, bad)
        assert MARK not in err.message and MARK not in str(err.detail)  # CFG-123
    # --- ingest.secrets.rules.extra (SEC-063): id, regex, optional group --------------------
    extra = "ingest.secrets.rules.extra"
    good = [{"id": "my.token", "regex": "tok_(?P<v>[a-z]{8})", "group": "v"}]
    assert registry.validate(extra, good, "user") == good
    for bad in (
        [{"id": "x", "regex": f"[{MARK}"}],
        [{"id": "x", "regex": "(a*)*"}],
        [{"id": "x", "regex": "abc", "group": "nope"}],  # the pattern has no such group
        [{"regex": "abc"}],  # no id
        [{"id": "x"}],  # no regex
        [{"id": "x", "regex": "a", "other": 1}],
        [{"id": "x", "regex": "(" * 5000}],  # RecursionError
        [{"id": "x", "regex": "a{99999999999}"}],  # OverflowError
    ):
        err = _refused(extra, bad)
        assert MARK not in err.message and MARK not in str(err.detail)
    # --- ingest.scope.path_rules (ING-181): a regular expression over the relative path ----
    scope = "ingest.scope.path_rules"
    rule = {"regex": r"docs/v(?P<version>[0-9.]+)/", "key": "version", "value": "1"}
    assert registry.validate(scope, [rule], "user") == [rule]
    assert registry.validate(scope, [{"glob": "docs/**", "key": "k", "value": "v"}], "corpus")
    for bad in (
        [{"regex": f"(?P<version>{MARK}", "key": "version", "value": "1"}],
        [{"regex": "[a-", "key": "k", "value": "v"}],
        [{"regex": 5, "key": "k", "value": "v"}],
        [{"glob": 5, "key": "k", "value": "v"}],
        [{"regex": "(" * 5000, "key": "k", "value": "v"}],  # over the length cap
        [{"regex": "(" * 1000, "key": "k", "value": "v"}],  # over the nesting cap
        [{"regex": "a{99999999999}", "key": "k", "value": "v"}],  # OverflowError
        ["docs/**"],
    ):
        err = _refused(scope, bad)
        assert MARK not in err.message and MARK not in str(err.detail)


def test_scope_path_rules_validator_refuses_an_entry_that_is_not_a_table__ING_181() -> None:
    """The registry refuses a list item that is not a table before the validator runs (the
    key's `item_type`); the validator refuses one on its own all the same, so that it is safe
    wherever it is called."""
    from retrellysrag.config.keys_ingest import _scope_rules_problem

    rule = {"regex": r"docs/v(?P<version>[0-9.]+)/", "key": "version", "value": "1"}
    view = None  # this validator reads no other key
    for bad in (["docs/**"], [rule, 5], [None]):
        assert _scope_rules_problem(bad, view) == "list of tables", bad  # type: ignore[arg-type]
    assert _scope_rules_problem([rule], view) is None  # type: ignore[arg-type]


def test_scope_path_rules_refuse_unknown_fields_and_nested_quantifiers__ING_181__SEC_065() -> None:
    """ING-181's entry fields are `glob` or `regex`, `key` and `value` (T9-2); a regex with a
    nested quantifier is refused with SEC-065's hint (U4-F3), through the check of
    `security.secrets` that the secret rules use."""
    registry = default_registry()
    scope = "ingest.scope.path_rules"
    rule = {"regex": r"docs/v(?P<version>[0-9.]+)/", "key": "version", "value": "1"}
    ok = [
        rule,
        {"glob": "docs/*", "key": "k", "value": "v"},
        {"regex": r"(?:[0-9a-f]{4}-){3}", "key": "k", "value": "v"},  # a fixed inner count
        {"regex": r"^(?:[0-9]{3}-)?x", "key": "k", "value": "v"},  # one `?` over a fixed count
    ]
    for layer in ("user", "corpus"):
        assert registry.validate(scope, ok, layer) == ok
    for field in ("tags", "extra", "id", "reason", "Key"):
        err = _refused(scope, [{"glob": "a", "key": "k", "value": "v", field: "x"}])
        assert "glob" in str(err.detail["expected"]) and "value" in str(err.detail["expected"])
    for bad in (
        {"glob": "a", "key": 5, "value": "v"},
        {"glob": "a", "key": "k", "value": ["v"]},
        {"regex": 7, "key": "k", "value": "v"},
    ):
        _refused(scope, [bad])
    hint = "spell the group out or use a character class"
    for bad in (
        r"^(a+)+$",
        r"(a*)*b",
        r"(?:\w+\.)+$",
        r"^(a|a)*$",  # an alternation under a repeat
        r"(?:ab|cd)+",
    ):
        for layer in ("user", "corpus"):
            err = _refused(scope, [{"regex": bad, "key": "k", "value": "v"}], layer)
            assert hint in str(err.detail["expected"]), bad
            assert bad not in err.message and bad not in str(err.detail), bad  # CFG-123
    # The second entry is the one refused: the check reads every entry.
    _refused(scope, [rule, {"regex": "^(a+)+$", "key": "k", "value": "v"}])


# One repeat written out `n` times before a `!` the path lacks: the probes of U4-F3, U15-F2 and
# U15-R1.
def _written_out(atom: str, n: int) -> str:
    return atom * n + "!"


# Path-rule regexes the check refuses for holding more than one repeat whose count can vary
# (U15-R1, the owner's limit of one): the probes of every earlier round, varying repeats in
# groups, alternations, lookarounds and conditionals, `?`, `{n,m}`, lazy and possessive forms.
_TWO_OR_MORE_VARYING = [
    _written_out(r"[\w/.]*", 6),  # U4-F3 and U15-F2
    _written_out(r"[\w/.]{0,255}", 6),  # U15-R1
    _written_out(r"[\w/.]{0,64}", 10),  # U15-R1
    _written_out(r"[^/]{0,4096}", 6),  # U15-R1
    _written_out(r".{0,9999}", 6),  # U15-R1
    r"[^/]{0,4096}[^/]{0,4096}x",  # FB-U15's known limit
    r"^v[0-9]{1,4}\.[0-9]{1,4}/.*",
    r"docs/.*/.*\.md",
    r"a+b+",
    r"x{2,}y*",
    r"a?b?",  # `?` varies: 0 or 1
    r"a??b+",  # lazy `?`
    r"a*+b++",  # possessive
    r"a{2,3}b{1,}",
    r"docs/.*?/.*?x",  # lazy
    r"docs/(?:.*)/(?P<v>[^/]+)",  # one inside a group
    r"(?=.*draft).*\.md",  # one inside a lookahead
    r"(?!.*draft)[^/]+\.md",  # one inside a negative lookahead
    r"(?:ab|c+)d*",  # one inside an alternation
    r"(x)?(?(1)a|b*)",  # one inside a conditional
    r"(?>a*)b*",  # one inside an atomic group
    r"(?:a|b)*c+",  # a single-character alternation is a class: still two repeats
    r"(?P<p>[^/]+)/(?P=p)/.+",
    r"^(?:a+)?$",  # an outer `?` over a repeat: SEC-065 passes it, the count does not
]
# Path-rule regexes with at most one varying repeat; a fixed count `{n}` or `{n,n}` is not
# counted, however large.
_AT_MOST_ONE_VARYING = [
    r"docs/v(?P<version>[0-9.]+)/",
    r"^docs/[^/]+/",
    r"(?:[0-9a-f]{4}-){3}",
    r"(?i)^releases/(?P<year>\d{4})/q(?P<quarter>[1-4])/",
    r"docs/",
    r"^v[0-9]{1,4}\.x",
    r"a{3}b{2,2}c*",
    r"docs/.*?x",
    r"x?",
    r"(?:ab){2}[^/]*",
    r"[\w/.]{0,65535}!",
    r"(?:a{3}){100}.*!",
    r"a{3}b{3}c{3}d{3}e{3}f{3}!",
    # At the alternation cap of 4 with the one varying repeat (U15-R4): the worst cases.
    r".*(?:aa|a)(?:aa|a)!",
    r"(?:aa|a).*(?:aa|a)!",
    r"[^/]*(?:aa|a)(?:aa|a)!",
    r".*?(?:ab|ab)(?:ab|ab)!",
    r".{0,4096}(?:aa|a)(?:aa|a)!",
    r".*(?:a|aa|aaa|aaaa)!",
    r".*(?:.|..|...|....)!",
]
_COUNT_LIMIT_SAYS = "at most one repeat whose count can vary"

# Path-rule regexes whose alternation groups allow more than 4 ways together (the product of
# their branch counts, U15-R4), wherever the groups sit; none has more than one varying repeat.
_OVER_THE_ALTERNATION_CAP = [
    "(?:aa|a)" * 22 + "!",  # U15-R4's probes
    "(?:ab|ab)" * 22 + "!",
    "(?:aa|a)" * 3 + "!",  # three two-way groups: 8
    ".*(?:aa|a)(?:aa|a)(?:aa|a)!",
    r"^(docs|notes|guides|api|blog)/",  # one five-way group
    "(?:" + "|".join("a" * k for k in range(1, 6)) + ")!",
    r"^(docs|notes|guides|api)/(?:ab|cd)",  # four ways times two
    r"(?:a(?:bb|cd)|ef)(?:gh|ij)",  # a group inside a group: 2 x 2 x 2
    r"(?=(?:ab|cd))(?:ef|gh)(?:ij|kl)",  # one inside a lookahead
    r"(?:ab|cd)?(?:ef|gh)(?:ij|kl)",  # one under `?`
    r"(?>(?:ab|cd))(?:ef|gh)(?:ij|kl)",  # one inside an atomic group
    r"(?:ab|cd)(?:ef|gh)(?P<x>ij|kl)",  # a capturing group counts too
]
# Path-rule regexes at or under the cap.
_AT_THE_ALTERNATION_CAP = [
    r"^(docs|notes)/[^/]+\.md$",
    r"^(docs|notes|guides|api)/[^/]+\.md$",  # one four-way group
    "(?:aa|a)(?:aa|a)!",  # two two-way groups: 4
    r"(?:a|b)(?:c|d)(?:e|f)(?:g|h)(?:i|j)",  # single characters: classes, no alternation
    r"(?:ab|ac)(?:ad|ae)(?:af|ag)",  # a shared first character: classes after it
]
_CAP_SAYS = "at most 4 ways together"


def test_scope_path_rules_refuse_alternation_product_over_the_cap__ING_181__SEC_065() -> None:
    """The alternation groups of a path-rule regex allow at most 4 ways together: the product
    of their branch counts, counted wherever the groups sit (U15-R4). Groups whose branches can
    match the same text backtrack through every combination with no repeat at all
    (`(?:aa|a)` 22 times: seconds on a 200-character path). An alternation the parser turns
    into a character class (single characters, a shared first character) is no group. The
    refusal names the limit and suggests a glob rule or separate rules, and never echoes the
    regex (CFG-123); it is the same on the user and the corpus layer."""
    registry = default_registry()
    scope = "ingest.scope.path_rules"
    rules = [{"regex": p, "key": "k", "value": "v"} for p in _AT_THE_ALTERNATION_CAP]
    for layer in ("user", "corpus"):
        assert registry.validate(scope, rules, layer) == rules
    for bad in _OVER_THE_ALTERNATION_CAP:
        for layer in ("user", "corpus"):
            err = _refused(scope, [{"regex": bad, "key": "k", "value": "v"}], layer)
            expected = str(err.detail["expected"])
            assert _CAP_SAYS in expected, (bad, expected)
            assert "glob rule" in expected and "separate rules" in expected, expected
            assert bad not in err.message and bad not in str(err.detail), bad  # CFG-123
    # The check reads every entry: the third is the one refused.
    _refused(scope, [rules[0], rules[1], {"regex": "(?:ab|cd)" * 3, "key": "k", "value": "v"}])


def test_scope_path_rules_refuse_more_than_one_varying_repeat__ING_181__SEC_065() -> None:
    """A path-rule regex holds at most one repeat whose count can vary (`*`, `+`, `?`, `{n,}`,
    `{n,m}` with m > n; greedy, lazy or possessive), wherever it sits; a fixed count `{n}` is not
    counted (U15-R1, the owner's limit). Adjacent varying repeats cost time polynomial in the
    path with a degree that grows with their number, bounded or not, and the rules run in the
    worker over every path. The refusal names the limit and suggests a glob rule, and never
    echoes the regex (CFG-123); it is the same on the user and the corpus layer."""
    registry = default_registry()
    scope = "ingest.scope.path_rules"
    rules = [{"regex": p, "key": "k", "value": "v"} for p in _AT_MOST_ONE_VARYING]
    for layer in ("user", "corpus"):
        assert registry.validate(scope, rules, layer) == rules
    for bad in _TWO_OR_MORE_VARYING:
        for layer in ("user", "corpus"):
            err = _refused(scope, [{"regex": bad, "key": "k", "value": "v"}], layer)
            expected = str(err.detail["expected"])
            assert _COUNT_LIMIT_SAYS in expected and "glob rule" in expected, (bad, expected)
            assert bad not in err.message and bad not in str(err.detail), bad  # CFG-123
    # The check reads every entry: the third is the one refused.
    _refused(scope, [rules[0], rules[1], {"regex": r"a*b?", "key": "k", "value": "v"}])


@pytest.mark.parametrize(
    "probe",
    [_written_out(r"[\w/.]{0,64}", 10), "(?:aa|a)" * 22 + "!", r".*(?:\w{62}|\w{61})!"],
    ids=["two-varying-repeats", "over-the-alternation-cap", "over-the-work-limit"],
)
def test_scope_path_rules_over_a_limit_ignored_at_load__ING_181__CFG_110(
    data_home: Path, probe: str
) -> None:
    """A stored path rule over a limit (U15-R1's and U15-R4's probes, and a tail over the work
    limit) is an invalid value at load, in the user file and in the corpus layer (CFG-110): the
    layer's list is ignored, other keys load."""
    write_config(
        data_home,
        f"[[ingest.scope.path_rules]]\nregex = '{probe}'\nkey = 'k'\nvalue = 'v'\n"
        "[ingest.chunk]\ntarget_tokens = 400\n",
    )
    snap = ConfigService(data_home / "config.toml", default_registry(), NoticeLog()).snapshot()
    found = {(i.key, i.layer, i.reason) for i in snap.user_layer.ignored}
    assert found == {("ingest.scope.path_rules", "user", "invalid_value")}
    assert snap.get("ingest.scope.path_rules") == []
    assert snap.get("ingest.chunk.target_tokens") == 400
    one = json.dumps([{"regex": r"docs/v(?P<version>[0-9.]+)/", "key": "k", "value": "v"}])
    for value, ignored in (
        (json.dumps([{"regex": probe, "key": "k", "value": "v"}]), True),
        (one, False),
    ):
        layer = _corpus([("ingest.scope.path_rules", value), ("ingest.chunk.target_tokens", "400")])
        reasons = {(i.key, i.reason) for i in layer.ignored}  # type: ignore[attr-defined]
        if ignored:
            assert reasons == {("ingest.scope.path_rules", "invalid_value")}
            assert "ingest.scope.path_rules" not in layer.values  # type: ignore[attr-defined]
        else:
            assert reasons == set()
            assert layer.values["ingest.scope.path_rules"] == json.loads(one)  # type: ignore[attr-defined]


# The bound on one search of an accepted path-rule regex over a path (U15-R1's and U15-R4's
# invariant). The slowest search, a worst case at the alternation cap, took about 0.17 s on the
# development machine; the bound leaves room for a loaded runner and is not under 1 s.
_SEARCH_BOUND_S = 1.0


@pytest.mark.slow  # about 2 s: the worst cases at the alternation cap over four paths
def test_accepted_path_rule_regexes_search_a_long_path_quickly__ING_181__SEC_065() -> None:
    """Evidence of the invariant (U15-R1, U15-R4): each regex of the lists above that the
    registry accepts, the worst cases at the alternation cap among them, searches a
    4,096-character adversarial path, a long run with no `!`, within `_SEARCH_BOUND_S`. The path
    grows by a quarter at each step, so a regex of polynomial or exponential cost that the check
    let through fails at a short path, not after minutes; a pattern of the accepted lists is
    searched over the whole path at once."""
    import time

    registry = default_registry()
    accepted = []
    candidates = (
        _AT_MOST_ONE_VARYING
        + _TWO_OR_MORE_VARYING
        + _AT_THE_ALTERNATION_CAP
        + _OVER_THE_ALTERNATION_CAP
    )
    for pattern in candidates:
        try:
            registry.validate("ingest.scope.path_rules", [{"regex": pattern}], "corpus")
        except RagError:
            continue
        accepted.append(pattern)
    assert set(_AT_MOST_ONE_VARYING + _AT_THE_ALTERNATION_CAP) <= set(accepted)
    paths = ("docs/" + "a" * 4091, "a/" * 2048, "docs/" + "1." * 2045 + "x", "ab" * 2048)
    assert {len(path) for path in paths} == {4096}
    known = set(_AT_MOST_ONE_VARYING + _AT_THE_ALTERNATION_CAP)
    for pattern in accepted:
        compiled = re.compile(pattern)
        for path in paths:
            # A pattern of the refused lists is here only when the check let it through: it
            # starts short, so its blow-up fails the test in seconds.
            length = len(path) if pattern in known else 16
            while True:
                start = time.perf_counter()
                compiled.search(path[:length])
                elapsed = time.perf_counter() - start
                assert elapsed < _SEARCH_BOUND_S, (pattern, length, elapsed)
                if length == len(path):
                    break
                length = min(len(path), length * 5 // 4 + 1)


# Path-rule regexes that pass the three limits but use a feature outside the allow-list (the
# owner's choice, 2026-12-18; the spec review's F8), each with the word its refusal names. The
# features sit at the top, inside groups and inside alternations. The first is F8's probe: 1.6 s
# on a 4,096-character path.
_REFUSED_FEATURES = [
    (r"(.+)\1x", "backreference"),
    (r"(.*)\1x", "backreference"),
    (r"(a)\1", "backreference"),
    (r"(?P<p>[^/]+)/(?P=p)/", "backreference"),
    (r"(a)(?:b(?:c\1))", "backreference"),  # inside nested groups
    (r"(a)(?:x|\1)", "backreference"),  # inside an alternation
    (r"(?=.*draft)", "lookahead or lookbehind"),
    (r"(?!draft)[^/]+", "lookahead or lookbehind"),
    (r"(?<=docs/)[^/]+", "lookahead or lookbehind"),
    (r"(?<!x)y", "lookahead or lookbehind"),
    (r"(?!)", "lookahead or lookbehind"),  # the parser's FAILURE node
    (r"(?:a|(?=b))c", "lookahead or lookbehind"),  # inside an alternation
    (r"(?:x(?:y(?<=y)))", "lookahead or lookbehind"),  # inside nested groups
    (r"(?=.*(?:aa|a)(?:aa|a)!)", "lookahead or lookbehind"),
    (r"(x)?(?(1)a|b)", "conditional"),
    (r"(x)?(?(1)ab|cd)(?(1)ef|gh)(?(1)ij|kl)", "conditional"),
    (r"(x)?(?:docs|(?(1)a|b))", "conditional"),  # inside an alternation
    (r"(?>a*)b", "atomic group"),
    (r"(?:docs|(?>notes))/", "atomic group"),  # inside an alternation
    (r"a*+b", "possessive repeat"),
    (r"(?:x[^/]++)", "possessive repeat"),  # inside a group
]
# Plain features the allow-list keeps: literals, escapes, classes, the anchors, every kind of
# group, alternation, repeats (greedy and lazy) and inline flags.
_PLAIN_FEATURES = [
    r"\Adocs/v(?P<version>[0-9.]+)/",
    r"^docs/[^/]+\.md$",
    r"\bdraft\b",
    r"\Bx\B",
    r"notes\Z",
    r"(?:docs|notes)/(\d{4})-\d{2}",
    r"[\w.-]+\.(?:md|txt)$",
    r"\.\/\-\\",
    r"(?i)^releases/(?P<year>\d{4})/",
    r"(?i:docs)/(?-i:Notes)",
    r"(?x) docs / v (?P<v> [0-9]+ )  # a comment",
    r"(?s)a.b",
    r"(?#a comment)docs/",
    r"[^/]*?x",
    r"\d\D\s\S\w\W",
    r"(?P<a>x)(?:y)(z)",
]
_FEATURE_SAYS = "a path-rule regex holds only literal characters"


def test_scope_path_rules_refuse_features_outside_the_allow_list__ING_181__SEC_065() -> None:
    """A path-rule regex holds only plain features: literal characters, character classes and
    their escapes, anchors, groups, alternation and repeats, inline flags too; a backreference,
    a lookahead or lookbehind, a conditional, an atomic group or a possessive repeat is refused
    wherever it sits (the owner's allow-list, 2026-12-18; the spec review's F8). A
    backreference passes the three limits and still costs time cubic in the path. The refusal
    names the feature and suggests a glob rule, never echoes the regex (CFG-123), and is the
    same on the user and the corpus layer."""
    registry = default_registry()
    scope = "ingest.scope.path_rules"
    plain = [{"regex": p, "key": "k", "value": "v"} for p in _PLAIN_FEATURES]
    for layer in ("user", "corpus"):
        assert registry.validate(scope, plain, layer) == plain
    for bad, feature in _REFUSED_FEATURES:
        for layer in ("user", "corpus"):
            err = _refused(scope, [{"regex": bad, "key": "k", "value": "v"}], layer)
            expected = str(err.detail["expected"])
            assert f"no {feature}" in expected, (bad, expected)
            assert _FEATURE_SAYS in expected and "glob rule" in expected, expected
            assert bad not in err.message and bad not in str(err.detail), bad  # CFG-123
    # The check reads every entry: the third is the one refused.
    _refused(scope, [plain[0], plain[1], {"regex": r"(a)\1", "key": "k", "value": "v"}])


def test_scope_path_rules_check_is_an_allow_list__ING_181__SEC_065(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """The check names what it accepts, not what it refuses: a parse node outside the allowed
    set is refused even when no refused feature is known for it, here a literal once literals
    are taken off the set. Its refusal says the regex holds a feature outside the list."""
    from retrellysrag.config import keys_ingest

    scope = "ingest.scope.path_rules"
    rule = [{"regex": "docs/[^/]+", "key": "k", "value": "v"}]
    assert default_registry().validate(scope, rule, "user") == rule
    with monkeypatch.context() as patch:
        patch.setattr(keys_ingest, "_PATH_REGEX_OPS", keys_ingest._PATH_REGEX_OPS - {"LITERAL"})
        expected = str(_refused(scope, rule).detail["expected"])
        assert "no feature outside that list" in expected and "glob rule" in expected, expected
    assert default_registry().validate(scope, rule, "user") == rule  # restored


# Accepted path-rule regexes timed over a long path: the worst forms the four limits let through
# that FB-U15d and FB-U15e could build. A varying repeat that can run the whole path, greedy or
# lazy, over a cheap or a costly class, before a tail at the work limit of 16 (alternation groups
# at the cap of 4 ways, literal, `.` and class runs); a repeat that can run at most 3 characters
# before 4 ways of wide case-folded classes; no varying repeat at all; anchors, flags and fixed
# counts before and after the repeat. The slowest took 0.47 s on a 4,096-character path on the
# development machine (macOS, Python 3.13; U15-E4); FB-U15e's report lists the others. These times
# are `re`'s: the rules are matched with the `regex` library under a time budget per path
# (`tests/ingest/test_metadata.py`), which is the bound; the limits are a first line.
_TIMED_ACCEPTED = [
    r".*(?:a|aa|aaa|aaaa)!",
    r".*(?:aa|a)(?:aa|a)!",
    r".*?(?:.|..|...|....)!",
    r"^.*(?:aa|a)(?:aa|a)$",
    r"[^/]*(?:ab|a)(?:b|ab)!",
    r"(?:\w{3625}|\w{2725}|\w{1825}|b).*!",  # FB-U15h: {4000}, {3000}, {2000} are over the size cap
    r"(?:a{3}){100}.*!",
    r".*(?:a{2}|a)(?:a{2}|a)!",  # 0.28 s: a counted repeat in each branch
    r"(?i:[a-z])*(?:a{2}|a)(?:a{2}|a)!",  # 0.32 s: a case-folded class as the repeat
    r"(.)*(?:a{2}|a)(?:a{2}|a)!",  # 0.35 s: a captured repeat runs a pass at a time
    r"([^/])+(?:a{2}|a)(?:a{2}|a)!",  # 0.35 s
    r"(.)*(?:a{2}){2}!",  # 0.30 s
    r"(?i:[^\d\s])*(?:a{2}|a)(?:a{2}|a)!",  # 0.30 s
    r".*?(?:[^/]{2}|[^/])(?:[^/]{2}|[^/])!",  # 0.29 s
    r".{0,4096}(?:.{2}|.)(?:.{2}|.)!",  # 0.27 s
    r"(?i:[a-z])*(?:a{3}|a{2}|a|b)!",
    r"(?i:[a-z])*(?:[^\d\s]|[^\d\s])(?:[^\d\s]|[^\d\s])!",  # 0.27 s: work 16
    r".*a{14}!",  # work 16: a counted repeat counts one step more
    r".*\w{3}!",  # a class counts 4: work 14
    r"(?i:[a-z])*(?i:[a-z]){3}!",
    r".*(?:a{2}){2}!",  # a counted group after the repeat, 4 a pass: work 15
    r".*(?:ab){2}!",
    r"a{2000}.*(?:aa|a)(?:aa|a)!",  # a wide fixed match before the repeat
    # The wide tails below are cut to the size cap, which weighs the text a count covers
    # (FB-U15h); FB-U15e timed them at {2048} and {64}{32}.
    r".{0,3}(?:(?:(?i:[a-z]){16}){10}|(?:(?i:[a-z]){16}){9}|(?:(?i:[a-z]){15}){10}|(?i:[a-z]){1100})!",
    r"\w{0,3}(?:(?i:[a-z]){410}|(?i:[a-z]){409}|(?i:[a-z]){408}|(?i:[a-z]){407})!",
    r"(?:a{2}|a).{0,3}?(?:(?i:[a-z]){818}|(?i:[a-z]){817})!",
    r"(?:a{2}|a)(?:a{2}|a).{0,3}(?i:[a-z]){1634}!",
    r"(?:(?i:[a-z]){410}|(?i:[a-z]){409}|(?i:[a-z]){408}|(?i:[a-z]){407})!",
    r"(.)*(?:a{3}|a{2}|a|b){1}!",  # 0.47 s, the slowest found (U15-E4): the tail counted once
]


@pytest.mark.slow  # about 15 s: the worst accepted forms over four or eight paths
def test_plain_path_rule_regexes_search_a_long_path_within_the_bound__ING_181__SEC_065() -> None:
    """Evidence of the invariant of the four limits (the owner's allow-list and work limit,
    2026-12-18): the accepted forms of `_TIMED_ACCEPTED` each search a 4,096-character
    adversarial path within `_SEARCH_BOUND_S`, and the start-anchored forms of `_TIMED_ANCHORED`,
    which have no work limit, do so on paths with newlines too. A form of `_REFUSED_FEATURES`,
    `_OVER_THE_WORK_LIMIT` or `_ANCHORED_NOT_EXEMPT` is timed too whenever the check accepts
    it, from a 16-character path
    that grows by a quarter, so that F8's backreference `(.+)\\1x` (1.6 s at 4,096 characters)
    and the wide tails after a long repeat (`.*(?:\\w{62}|\\w{61}|\\w{60}|\\w{59})!`, 2.3 s) fail
    here once let through."""
    import time

    registry = default_registry()

    def accepted(pattern: str) -> bool:
        try:
            registry.validate("ingest.scope.path_rules", [{"regex": pattern}], "corpus")
        except RagError:
            return False
        return True

    timed = _TIMED_ACCEPTED + _TIMED_ANCHORED
    assert [p for p in timed if not accepted(p)] == []
    refused = [p for p, _ in _REFUSED_FEATURES] + _OVER_THE_WORK_LIMIT + _ANCHORED_NOT_EXEMPT
    let_through = [p for p in refused if accepted(p)]
    paths = ("docs/" + "a" * 4091, "a/" * 2048, "docs/" + "1." * 2045 + "x", "ab" * 2048)
    # Paths with newlines, where `^` under (?m) matches after each one.
    lines = ("a\n" * 2048, "\n" + "a" * 4095, "docs/" + "a\n" * 2045 + "x", "\n" * 4096)
    assert {len(path) for path in paths + lines} == {4096}
    for pattern in timed + let_through:
        compiled = re.compile(pattern)
        anchored = pattern in _TIMED_ANCHORED or pattern in _ANCHORED_NOT_EXEMPT
        for path in paths + lines if anchored else paths:
            length = len(path) if pattern in timed else 16
            while True:
                start = time.perf_counter()
                compiled.search(path[:length])
                elapsed = time.perf_counter() - start
                assert elapsed < _SEARCH_BOUND_S, (pattern, length, elapsed)
                if length == len(path):
                    break
                length = min(len(path), length * 5 // 4 + 1)


# Path-rule regexes over the work limit (the owner's choice A, 2026-12-18): one repeat that can
# run past 3 characters, then a tail whose work, the characters each way of the alternation
# groups tests after that repeat, added up, with a character class, `\b`, `\B` or a cased letter
# under `(?i)` counting 4, a counted repeat `{n}` one more and a pass of a counted group 4 more,
# is over 16. The search tries the tail at every start and every place
# the repeat can stop: time quadratic in the path times that work. Times are the longest search
# over the four paths of the timing test on the development machine. The first nine were
# FB-U15d's known limit.
_OVER_THE_WORK_LIMIT = [
    r".*(?:\w{62}|\w{61}|\w{60}|\w{59})!",  # 2.3 s
    r"[^/]*(?:[a-z]{62}|[a-z]{61}|[a-z]{60}|[a-z]{59})!",  # 2.3 s
    r".*(?:a{256}|a{255}|a{254}|a{253})!",  # 1.5 s
    r".*(?:.{64}){16}!",  # 1.4 s
    r".*(?:.{1000}|.{999}|.{998}|.{997})!",  # 2.3 s
    r".*(?:\w{4}|\w{3})(?:\w{4}|\w{3})!",  # 0.53 s: class repeats in each branch
    r".*(?:\w{8}|\w{7}|\w{6}|\w{5})!",  # 0.47 s
    r".*(?:.{62}|.{61}|.{60}|.{59})!",  # 0.42 s
    r".*(?:[a-z]{30}|b)!",  # 0.39 s
    r".*(?:a{8}|a{7}|a{6}|a{5})!",  # each way counts: 34, where the widest way is 10
    r".*a{2}a{2}a{2}a{2}a{2}a{2}a{2}!",  # a counted repeat is one step more: 22, else 15
    r".*a{15}!",  # 17, where `.*a{14}!` (16) passes
    r".*(?:a{2}){16}!",  # 1.2 s: a pass of a counted group counts 4 (0.07 s a pass)
    r".*(?:a{3}){5}!",
    r"(?i:[a-z])*(?:a{2}){5}!",  # 0.43 s at work 11 if a pass counted nothing
    r"(?i:[^\d\s])*(?:.{2}){5}/{2}x",  # 0.45 s at work 13 likewise
    r".*.{100}!",  # 0.10 s: one way, 101 characters
    r".*\w{30}!",  # 0.27 s
    r".*\w{4}!",  # a class counts 4: work 18, where `.*a{14}!` (16) passes
    r".*(?:\w{4}|\w{3}|\w{2}|\w)!",  # 0.32 s at work 14 if a class counted 1
    r"(?i).*(?:A|AA|AAA|AAAA)!",  # a cased letter under (?i) counts 4: work 32
    r".*\B(?:a\B|aa\B)\B(?:a|aa)!",  # \b and \B count 4: work 30
    r"\b.*\b(?:aa|a)(?:aa|a)\b!",
    r"(?i).*(?:A{62}|A{61}|A{60}|A{59})!",  # 2.3 s
    r"\w*(?:\w{62}|\w{61}|\w{60}|\w{59})!",  # 2.2 s
    r".*?(?:.{256}|.{255}|.{254}|.{253})!",  # lazy: 0.92 s
    r".{0,4096}(?:a{62}|a{61}|a{60}|a{59})!",  # bounded but long: 0.64 s
    r".*(?:a{62}|a{61}|a{60}|a{59})$",
    r".*\b(?:\w{256}|\w{255}|\w{254}|\w{253})\b!",
    r".*(?:.{128}|.{127})(?:.{128}|.{127})!",  # 0.88 s
    r".*(?:(?:a|b){31}|a{30})(?:a{30}|a{29})!",  # 0.92 s
    r"(?:a{31}|a{30}).*(?:a{30}|a{29})!",  # ways before the repeat count too: 0.43 s
    r"(?:aa|a)(?:aa|a).*\w{3}!",  # 4 ways before times 13
    r"(.*)\w{30}!",  # the repeat inside a group: the tail runs on after it
    r"(?:x(?:y.*))\w{30}!",  # nested two deep
    r"(?:x|.*)(?:\w{8}|\w{7})!",  # inside a branch
    r".*?\w{30}!",
    r"(?:ab){0,2}\w{30}!",  # can run 4 characters: two of two
    r".{0,4}\w{30}!",
    # 1.2 s and 3.3 s at {2048} and {1000}, now over the size cap (FB-U15h)
    r".{0,16}(?:(?i:[a-z]){410}|(?i:[a-z]){409}|(?i:[a-z]){408}|(?i:[a-z]){407})!",
    r".{0,64}(?:(?i:[a-z]){410}|(?i:[a-z]){409}|(?i:[a-z]){408}|(?i:[a-z]){407})!",
    # U15-E3: each fails when one calibrated guard alone is removed (P1 to P4).
    r".*(.){14}!",  # P1: a capturing group is not one character (0.55 s if let through)
    r".*(?:(.)(.)){7}!",  # P2: a longer body costs a pass (0.37 s)
    r".*(?i:A{14})!",  # P3: a scoped flag reaches the tail (0.15 s)
    r"(?i:.*A{14})!",  # P4: a scoped flag reaches the walk inside its group
]
# Common path rules and edge forms the work limit keeps: a short tail after a long repeat, a
# repeat that can run at most 3 characters before a wide tail, no varying repeat at all.
_WITHIN_THE_WORK_LIMIT = [
    r"objects/[0-9a-f]{64}/",
    r"^docs/.*\.md$",
    r"(?:drafts|notes)/[^/]+\.txt$",
    r"^(docs|notes|guides|api)/[^/]+\.md$",  # 4 ways times 4
    r"docs/v(?P<version>[0-9.]+)/",
    r"[\w.-]+\.(?:md|txt)$",
    r"(?i)^releases/(?P<year>\d{4})/",
    r"x?[0-9a-f]{64}/",
    r"v[0-9]{1,3}/[0-9a-f]{64}/",
    r"(?:abc)?\w{2000}!",
    r".*a{14}!",
    r".*\w{3}!",
    r".{0,3}(?:(?i:[a-z]){410}|(?i:[a-z]){409}|(?i:[a-z]){408}|(?i:[a-z]){407})!",
]
_WORK_SAYS = "at most 16 work"


def test_scope_path_rules_refuse_work_over_the_limit_after_a_long_repeat__ING_181__SEC_065() -> (
    None
):
    """A path-rule regex whose one varying repeat can run past 3 characters has at most 16 work
    after it: the characters each way of the alternation groups tests after that repeat, added
    up, a character class, `\\b`, `\\B` or a cased letter under `(?i)` counting 4, a counted
    repeat `{n}` one more and each pass of a counted group 4 more, and the ways before the
    repeat multiplying it (the owner's choice A, 2026-12-18; FB-U15d's open invariant). The
    repeat may sit in a group, nested groups or a branch, greedy or lazy. A repeat that can run
    at most 3 characters, a regex with no varying repeat and a start-anchored regex (the next
    test) have no work limit. The refusal names the limit and suggests a glob rule, never echoes
    the regex (CFG-123), and is the same on the user and the corpus layer. The earlier limits
    are checked first: a regex over two limits is refused with the earlier one's text."""
    registry = default_registry()
    scope = "ingest.scope.path_rules"
    rules = [{"regex": p, "key": "k", "value": "v"} for p in _WITHIN_THE_WORK_LIMIT]
    for layer in ("user", "corpus"):
        assert registry.validate(scope, rules, layer) == rules
    for bad in _OVER_THE_WORK_LIMIT:
        for layer in ("user", "corpus"):
            err = _refused(scope, [{"regex": bad, "key": "k", "value": "v"}], layer)
            expected = str(err.detail["expected"])
            assert _WORK_SAYS in expected and "glob rule" in expected, (bad, expected)
            assert bad not in err.message and bad not in str(err.detail), bad  # CFG-123
    # The check reads every entry: the third is the one refused.
    _refused(scope, [rules[0], rules[1], {"regex": r".*\w{30}!", "key": "k", "value": "v"}])
    # Over the work limit and an earlier one: the earlier limit's text, unchanged.
    for bad, says in (
        (r"(.+)+\w{30}!", "no repeat of varying count inside a repeat"),
        (r".*.*\w{30}!", _COUNT_LIMIT_SAYS),
        (r".*(?:ab|cd)(?:ef|gh)(?:ij|kl)\w{30}!", _CAP_SAYS),
        (r"(?=x).*\w{30}!", "no lookahead or lookbehind"),
    ):
        expected = str(
            _refused(scope, [{"regex": bad, "key": "k", "value": "v"}]).detail["expected"]
        )
        assert says in expected and _WORK_SAYS not in expected, (bad, expected)


# Start-anchored path-rule regexes: `^` (or `\A`) as the first node, outside any group or
# alternation, and no multiline flag anywhere. A search tries them at one start only, so they
# have no work limit (the owner's choice, 2026-12-19); the other four limits still apply.
_ANCHORED_EXEMPT = [
    r"^docs/.*/\d{4}-\d{2}-\d{2}\.md$",  # work 44 unanchored
    r"^[^/]+/objects/[0-9a-f]{64}/",
    r"^(?:docs|notes|guides|api)/[^/]+/index\.html$",
    r"^.*\w{30}!",
    r"^.*(?:.{1000}|.{999}|.{998}|.{997})!",
    r"(?x) ^ .* \w{30} !",  # verbose: flags are no node
    r"(?:^.*)\w{30}!",  # `re` reads a plain non-capturing group as its contents
    r"\A.*\w{30}!",
]
# The worst start-anchored forms built (FB-U15e's report): wide case-folded and captured tails,
# counted groups of many passes, lazy, `(?s:.)`, ways before the repeat. The slowest took 0.18 s
# on the eight paths of the timing test (development machine) at the counts FB-U15e built
# ({2048}, {1000}); the counts are now cut to the size cap, which weighs the text a count covers
# (FB-U15h).
_TIMED_ANCHORED = [
    r"^.*(?:(?i:[a-z]){410}|(?i:[a-z]){409}|(?i:[a-z]){408}|(?i:[a-z]){407})!",
    r"^[^/]*(?:(?:(?i:[a-z]){16}){10}|(?:(?i:[a-z]){16}){9}|(?:(?i:[a-z]){15}){10}|(?i:[a-z]){1100})!",
    r"^[^/]*(?:(.){1363}|(.){1362}|(.){1361}|(.){1360})!",
    r"^[^/]*?(?:(.){1363}|(.){1362}|(.){1361}|(.){1360})!",
    r"^(?s:.)*(?:(?:.{2}){455}|(?:.{2}){454}|(?:.{2}){453}|(?:.{2}){452})!",
    r"^[^/]*(?:(?:a{2}){455}|(?:a{2}){454}|(?:a{2}){453}|(?:a{2}){452})!",
    r"^(?:ab|a)[^/]*(?:(.){2048}|(.){2047})!",
    r"\A[^/]*(?:(?i:[a-z]){410}|(?i:[a-z]){409}|(?i:[a-z]){408}|(?i:[a-z]){407})!",
    r"^[^/]*(?:[^/]{62}|[^/]{61}|[^/]{60}|[^/]{59})!",
    r"(?i)^.*(?:A{62}|A{61}|A{60}|A{59})!",
    # A class of three members at the size cap (U15-G1, FB-U15h; FB-U15e's forms at {2048} and
    # FB-U15g's at {1025} are now over it)
    r"^(?i:[^\d\s])*(?:((?i:[^\d\s])){293}|((?i:[^\d\s])){292}|((?i:[^\d\s])){291}|((?i:[^\d\s])){290})!",
    r"(?i)^([^\d\s])*?(?:([^\d\s]){455}|([^\d\s]){454}|([^\d\s]){453}|([^\d\s]){452})!",
]
# Anchored-looking forms the exemption does not cover, each over the work limit: a multiline
# flag, global or scoped, anywhere (`^` then matches after every newline); `^` inside a
# capturing or flag group, a branch or after another node.
_ANCHORED_NOT_EXEMPT = [
    r"(?m)^[^/]*(?:[^/]{62}|[^/]{61}|[^/]{60}|[^/]{59})!",  # 0.42 s on `a\n` repeated
    r"(?m)^.*\w{30}!",
    r"^.*\w{30}(?m:!)",
    r"(?m)\A.*\w{30}!",
    r"(^.*)\w{30}!",
    r"(?i:^).*\w{30}!",
    r"(?:^|x).*\w{30}!",
    r"^a|.*\w{30}!",
    r"x^.*\w{30}!",
    r"\b^.*\w{30}!",
]


def test_scope_path_rules_start_anchored_regex_has_no_work_limit__ING_181__SEC_065() -> None:
    """A path-rule regex whose first node is `^` or `\\A`, outside any group or alternation,
    with no multiline flag, global `(?m)` or scoped `(?m:...)`, has no work limit: a search
    tries it at one start only (the owner's choice, 2026-12-19). `^` inside a group or a branch,
    after another node, or under a multiline flag gets the work limit, refused with its text.
    The other four limits still apply to an anchored regex, each with its own text."""
    registry = default_registry()
    scope = "ingest.scope.path_rules"
    rules = [{"regex": p, "key": "k", "value": "v"} for p in _ANCHORED_EXEMPT + _TIMED_ANCHORED]
    for layer in ("user", "corpus"):
        assert registry.validate(scope, rules, layer) == rules
    for bad in _ANCHORED_NOT_EXEMPT:
        for layer in ("user", "corpus"):
            err = _refused(scope, [{"regex": bad, "key": "k", "value": "v"}], layer)
            expected = str(err.detail["expected"])
            assert _WORK_SAYS in expected and "glob rule" in expected, (bad, expected)
            assert "start the regex with ^ outside any group and without (?m)" in expected
    for bad, says in (
        (r"^(a+)+$", "no repeat of varying count inside a repeat"),
        (r"^.*.*\w{30}!", _COUNT_LIMIT_SAYS),
        (r"^.*(?:ab|cd)(?:ef|gh)(?:ij|kl)!", _CAP_SAYS),
        (r"^(?=x).*\w{30}!", "no lookahead or lookbehind"),
        (r"^(.+)\1x", "no backreference"),
    ):
        expected = str(
            _refused(scope, [{"regex": bad, "key": "k", "value": "v"}]).detail["expected"]
        )
        assert says in expected, (bad, expected)


# Capturing groups whose body is empty: `regex` takes time quadratic in a run of them when it
# compiles (`(){8189}`, at the size cap: 0.3 s; `(?P<n>){4000}`: 71 ms; FB-U15h), and no path
# rule needs one. A body is empty when it holds nothing but empty groups, repeats and
# alternations of them: a comment, white space under (?x) or `(?:)` is no item. Refused as a
# feature outside the allow-list, wherever the group sits.
_EMPTY_GROUPS = [
    r"()",
    r"(){8189}",
    r"docs/()x",
    r"(?P<n>)",
    r"(?P<n>){2339}",
    r"((?:))",
    r"((?i:))",  # a scoped flag group with nothing inside is no item
    r"(?:()){2729}",
    r"(?i:()){2339}",
    r"((?#a comment)){1091}",
    "(?x)( ){5458}",
    r"((?:){3}){963}",
    r"(|)",
    r"(?:()|a)",
    r"(()){100}",
    r"x(?:a|(?P<v>))",
]
# Groups with an item in their body, and non-capturing empty groups, which `regex` compiles
# fast (`(?:){4094}`: 0.1 ms), are kept.
_NOT_EMPTY_GROUPS = [
    r"(?:){4094}",
    r"(?:(?:){2}){1091}",
    r"(?i:){3275}",
    r"(\b){4094}",
    r"(^)x",
    r"(a{0})x",
    r"(a{0}){2729}",
    r"(?P<n>x){2047}",
]
_EMPTY_SAYS = "no empty capturing group"


def test_scope_path_rules_refuse_empty_capturing_groups__ING_181__SEC_065(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """A path-rule regex holds no capturing group, plain or named, whose body is empty
    (FB-U15h): `regex` compiles a run of them in time quadratic in its length, up to 0.3 s within
    the size cap. The refusal names the feature, suggests a glob rule, never echoes the regex
    (CFG-123), is the same on the user and the corpus layer, and comes before `regex` is asked
    to compile. A group with an item in its body, and an empty non-capturing group, are kept."""
    import regex

    from retrellysrag.config import keys_ingest

    registry = default_registry()
    scope = "ingest.scope.path_rules"
    real = regex.compile

    def never(pattern: str, *args: object, **kwargs: object) -> object:
        raise AssertionError(f"regex.compile called on an empty group: {pattern[:40]}")

    with monkeypatch.context() as patch:
        patch.setattr(keys_ingest.regex, "compile", never)
        for bad in _EMPTY_GROUPS:
            for layer in ("user", "corpus"):
                err = _refused(scope, [{"regex": bad, "key": "k", "value": "v"}], layer)
                expected = str(err.detail["expected"])
                assert _EMPTY_SAYS in expected, (bad, expected)
                assert _FEATURE_SAYS in expected and "glob rule" in expected, expected
                assert bad not in err.message and bad not in str(err.detail), bad  # CFG-123
    assert regex.compile is real  # restored
    kept = [{"regex": p, "key": "k", "value": "v"} for p in _NOT_EMPTY_GROUPS]
    for layer in ("user", "corpus"):
        assert registry.validate(scope, kept, layer) == kept


# Path-rule regexes that `re` and the `regex` library (VERSION0, which matches the rules) read
# differently, each refused as a feature outside the allow-list with the word its refusal names:
# a brace that is not a count is a fuzzy-matching constraint in `regex` (`{e<=1}`) and a literal
# in `re`; a `[` inside a class opens a POSIX class (`[:alpha:]`) or a nested set in `regex`. The
# check reads the text conservatively: a comment is read as regex text.
_ENGINES_DIFFER = [
    (r"(?:docs){e<=1}", "brace"),
    (r"docs{e}", "brace"),
    (r"(?:ab){i<=1,d<=1}", "brace"),
    (r"\N{LATIN SMALL LETTER A}{e<=1}", "brace"),
    ("(?x)a # a comment\nb{e<=1}", "brace"),
    (r"a{1, 3}", "brace"),  # a literal in both engines, refused all the same: write \{
    (r"x{", "brace"),
    (r"[{]", "brace"),
    (r"(?#{e<=1})a", "brace"),  # a comment is read as text
    (r"(?#[)a{e<=1}", "brace"),
    (r"[[:alpha:]]+", "[ inside a character class"),
    (r"[[:digit:]]", "[ inside a character class"),
    (r"[[a-z]]", "[ inside a character class"),
    (r"[a-z--[aeiou]]", "[ inside a character class"),
    # A `]` first in a class is a member, after an optional `^` (U15-G3): `re` reads
    # `[][:alpha:]]` as one class of `]`, `[`, `:` and the letters of `alpha`, `regex` as `]` and
    # the POSIX class; on `b]` the first finds no match under `re` and a match under `regex`.
    (r"[][:alpha:]]", "[ inside a character class"),
    (r"[^][:alpha:]]", "[ inside a character class"),
]
# Forms both engines read alike, kept.
_ENGINES_AGREE = [
    r"a\{1\}",
    r"[\[\]]",
    r"\N{LATIN SMALL LETTER A}x",
    r"a{2}",
    r"a{2,}x",
    r"a{,3}",
    r"a{2,3}",
    r"[]a]",
    r"[^]a]",
    r"docs/\{draft\}/",
    "(?x) docs / v{2} # a comment",
]
# Forms `re` compiles and the `regex` library refuses: a constraint after a repeat. The scan of
# `_engine_feature` refuses them before `regex` is asked (U15-H1).
_REGEX_REFUSES = [r"a*{e<=1}", r"a{2}{e<=1}", r"(?:ab)+{e<=1}"]


def test_scope_path_rules_compile_with_the_matching_engine__ING_181__SEC_065() -> None:
    """A path-rule regex is accepted only when the engine that matches it, the `regex` library
    under VERSION0, compiles it (the owner's choice, 2026-12-19), so a rule accepted at write
    compiles at match time: the known forms `re` compiles and `regex` refuses are refused before
    `regex` is asked, as text the engines read differently (U15-H1; the refusal of a form that
    `regex` alone refuses is tested with a stub). A form the two engines read differently is
    refused as a feature outside
    the allow-list (fuzzy constraints, POSIX classes and nested sets), never echoing the regex
    (CFG-123); forms they read alike are kept, and every accepted rule compiles with `regex`."""
    import regex

    registry = default_registry()
    scope = "ingest.scope.path_rules"
    for bad in _REGEX_REFUSES:
        re.compile(bad)  # `re` compiles it
        with pytest.raises(regex.error):
            regex.compile(bad, regex.VERSION0)
        # Refused before `regex` is asked (U15-H1): the brace after the repeat is text the two
        # engines read differently.
        expected = str(
            _refused(scope, [{"regex": bad, "key": "k", "value": "v"}]).detail["expected"]
        )
        assert "no brace" in expected and _FEATURE_SAYS in expected, (bad, expected)
    for bad, feature in _ENGINES_DIFFER:
        for layer in ("user", "corpus"):
            err = _refused(scope, [{"regex": bad, "key": "k", "value": "v"}], layer)
            expected = str(err.detail["expected"])
            assert f"no {feature}" in expected, (bad, expected)
            assert _FEATURE_SAYS in expected and "glob rule" in expected, expected
            assert bad not in err.message and bad not in str(err.detail), bad  # CFG-123
    kept = [{"regex": p, "key": "k", "value": "v"} for p in _ENGINES_AGREE]
    for layer in ("user", "corpus"):
        assert registry.validate(scope, kept, layer) == kept
    every = (
        _ENGINES_AGREE
        + _PLAIN_FEATURES
        + _WITHIN_THE_WORK_LIMIT
        + _TIMED_ACCEPTED
        + _ANCHORED_EXEMPT
        + _TIMED_ANCHORED
        + _AT_MOST_ONE_VARYING
        + _AT_THE_ALTERNATION_CAP
        + _WITHIN_THE_SIZE_CAP
    )
    for pattern in every:
        assert registry.validate(scope, [{"regex": pattern}], "corpus")
        regex.compile(pattern, regex.VERSION0)


# The size cap (FB-U15f, FB-U15h): the `regex` library writes a counted repeat out in full when
# it compiles it (`a{1000000}`: 280 MB, `a{100000000}`: 26 GB), where `re` keeps a count. The size
# is read from the regex's own text, never from a parser's view (U15-H1: `re`'s parse merges
# duplicate class members and folds single-character alternatives into a class, both of which
# `regex` writes out): each character counts once for every copy the repeats around it make (a
# count's minimum, one more when it can vary, at least one), and the sum is at most 16,384
# `[CAL]`, checked before `regex` compiles the regex. So `a{16377}` (16,377 for the `a` and 7 for
# the count's own text) is at the cap.
_CJK = "".join(chr(0x4E00 + 2 * i) for i in range(5000))  # every other code point: no ranges
_NON_BMP = "".join(chr(0x20000 + 2 * i) for i in range(1000))
_W, _D, _E9 = "\\w", "\\d", "\\xe9"
_OVER_THE_SIZE_CAP = [
    r"a{16378}",  # one over: 16,378 and the count's 7 characters
    r"a{16385}",
    r"a{1000000}",
    r"a{4294967294}",
    r"(?:a{2}){8193}",
    r"(?:ab){8193}",
    r"a{16384,}",  # a count that can vary counts one more
    r"a{16376,}",  # 16,377 for the `a`, one more as the count varies, and 8 for `{16376,}`
    r"(?:a){4000}",  # a group's text, `(?:` and `)` included, is copied with it
    r"(?:a|b){2400}",  # `|` is text too
    r"(.){8193}",
    r"(?:a{20000}){0}",  # a repeat counts its body at least once
    r"(?:\w{4000}|\w{3000}|\w{2000}|\w{8000})",
    r"(?:(?:a{128}){128}){2}",
    r"[ab]{8193}",
    r"[^ab]{5462}",
    r"[a-z0-9]{8193}",
    r"[\w\d]{8193}",
    f"[{_CJK[:4000]}]{{16000}}",  # U15-G1's form, within the length cap
    f"[{_NON_BMP}]{{16000}}",
    f"[{_CJK[:4000]}]{{5}}",
    # FB-U15e's slowest start-anchored forms, and FB-U15g's replacements at {1025}
    r"^(?i:[^\d\s])*(?:((?i:[^\d\s])){2048}|((?i:[^\d\s])){2047}|((?i:[^\d\s])){2046}|((?i:[^\d\s])){2045})!",
    r"(?i)^([^\d\s])*?(?:([^\d\s]){2048}|([^\d\s]){2047}|([^\d\s]){2046}|([^\d\s]){2045})!",
    r"^(?i:[^\d\s])*(?:((?i:[^\d\s])){1025}|((?i:[^\d\s])){1024}|((?i:[^\d\s])){1023}|((?i:[^\d\s])){1022})!",
    r"(?i)^([^\d\s])*?(?:([^\d\s]){1025}|([^\d\s]){1024}|([^\d\s]){1023}|([^\d\s]){1022})!",
    # U15-H1: what `re`'s parse merges and `regex` writes out. Duplicate class members (`re`
    # keeps one `\w`; 4.3 GB to compile), and single-character alternatives `re` folds into a
    # class (3.7 GB), each of size 16,000 or less by `re`'s parse.
    f"[{_W * 2040}]{{16000}}",
    f"docs/[{_D * 2040}]{{3000}}x",
    f"[{_W * 2040}]{{2000}}",
    f"[{'a-b' * 1360}]{{1000}}",
    f"[{'a' * 4086}]{{16000}}",
    f"[{_E9 * 1000}]{{16000}}",
    f"[{'é' * 1000}]{{16000}}",
    f"(?i)[{'aA' * 2000}]{{16}}",  # one member under case folding
    "(?:" + "|".join(["a"] * 2000) + "){8000}",
    "(?:" + "|".join([_W] * 1360) + "){8000}",
    "(?:" + "|".join(_CJK[:2000]) + "){8000}",  # distinct single characters: one class
    "(?:" + "|".join("a" + c for c in _CJK[:1300]) + "){4000}",  # a shared first character
    # The text a count covers is delimited as both engines read it: an escape is all of its
    # characters, a class ends at its first unescaped `]` that is not its first member, a comment
    # `(?#...)` at its first unescaped `)`, and under (?x) a count follows white space and `#`
    # comments to the item before them; global and scoped (?x) and (?-x) are both read.
    r"\x41{4096}",
    r"\U0001F600{1638}",  # `\U` and eight hex digits are one item (U15-J3, X1)
    r"\N{LATIN SMALL LETTER A}{700}",
    r"[]abcdefgh]{4000}",
    r"[^]abcdefgh]{4000}",
    r"[\]abcdefgh]{4000}",
    r"(?:a(?#\))aaa){3000}",
    r"(?:aaaa)(?#a comment){4000}",
    r"(?:aaaaaaaaaaaa)(?#){1500}",  # the count covers the group, not the comment before it
    r"a(?#cc){16377}",  # the comment counts once
    "(?x)(?:aaaa) {4000}",
    "(?x)(?:aaaa) # a comment\n{4000}",
    "(?x)(?:aaaa#)\n){2000}",
    "#(?:aaaaaaa){1000}\n(?x:(?:aaaaaa) {1000})",
    "(?x)(?-x:#(?:aaaaaaa){1000}\n)(?:aaaaaa) {1000}",
]
_WITHIN_THE_SIZE_CAP = [
    r"a{16377}",
    r"a{0,4294967294}",  # a varying count is not written out
    r".{0,100000}",
    r"(?:a{2}){1819}",
    r"(?:\w{3625}|\w{2725}|\w{1825}|b).*!",
    r"(?:(?:a{20}){40})",
    r"[ab]{4094}",
    r"[^ab]{3275}",
    r"[a-z0-9]{2047}",
    r"(.){5459}",
    f"[{_CJK[:4000]}]{{4}}",
    f"[{_NON_BMP}]{{16}}",
    f"[{_W * 2040}]{{4}}",
    "(?:" + "|".join(_CJK[:2000]) + "){4}",  # `re` folds it into a class: no alternation
    r"(?:aaaa)(?#a comment){1600}",
    "(?x)(?:aaaa) # a comment\n{2000}",
    # A verbose comment that holds a group opener and a count. Read without (?x), the opener is
    # read whole, so the count follows no item and counts once (U15-J3, X3 and X4).
    "(?x)#(?P<nm>{16384}",
    "(?x)#(?i:{16384}",
]
_SIZE_SAYS = "counts expand to at most 16384"


def test_scope_path_rules_refuse_counts_over_the_size_cap__ING_181__SEC_065(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """A path-rule regex whose text, each character counted once for every copy the repeats
    around it make, adds up past 16,384 is refused with the size cap's text, after `re` compiles
    it and before the `regex` library is asked to (which would write the counts out); regexes at
    the cap are kept. The size is read from the text, so what `re`'s parse merges (duplicate
    class members, single-character alternatives folded into a class) still counts (U15-H1). The
    refusal never echoes the regex (CFG-123)."""
    import regex

    from retrellysrag.config import keys_ingest

    registry = default_registry()
    scope = "ingest.scope.path_rules"
    compiled: list[str] = []
    real = regex.compile

    def never(pattern: str, *args: object, **kwargs: object) -> object:
        # Never compiled for real: `a{4294967294}` would take all the memory there is.
        raise AssertionError(f"regex.compile called before the size cap: {pattern[:20]}")

    def spy(pattern: str, *args: object, **kwargs: object) -> object:
        compiled.append(pattern)
        return real(pattern, *args, **kwargs)

    with monkeypatch.context() as patch:
        patch.setattr(keys_ingest.regex, "compile", never)
        for bad in _OVER_THE_SIZE_CAP:
            err = _refused(scope, [{"regex": bad, "key": "k", "value": "v"}], "corpus")
            expected = str(err.detail["expected"])
            assert _SIZE_SAYS in expected and "glob rule" in expected, (bad, expected)
            assert bad not in err.message and bad not in str(err.detail), bad
        patch.setattr(keys_ingest.regex, "compile", spy)
        kept = [{"regex": p, "key": "k", "value": "v"} for p in _WITHIN_THE_SIZE_CAP]
        assert registry.validate(scope, kept, "user") == kept
        assert compiled == _WITHIN_THE_SIZE_CAP
    assert regex.compile is real  # restored


def test_scope_path_rules_refused_forms_never_reach_the_regex_compile__ING_181__SEC_065(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """The `regex` library compiles a path-rule regex only after every other check has passed
    (U15-H1), so that a refused rule never costs that compile: each refused form of the lists
    above, whichever check refuses it, is refused with `regex.compile` replaced by a stub that
    fails the test when called. The forms `re` compiles and `regex` refuses are among them: the
    scan of the text forms the two engines read differently refuses them first."""
    import regex

    from retrellysrag.config import keys_ingest

    scope = "ingest.scope.path_rules"
    real = regex.compile

    def never(pattern: str, *args: object, **kwargs: object) -> object:
        raise AssertionError(f"regex.compile called on a refused rule: {pattern[:40]}")

    nested = [r"^(a+)+$", r"(a*)*b", r"(?:\w+\.)+$", r"^(a|a)*$", r"(?:ab|cd)+"]
    refused = (
        nested
        + _TWO_OR_MORE_VARYING
        + _OVER_THE_ALTERNATION_CAP
        + [p for p, _ in _REFUSED_FEATURES]
        + _OVER_THE_WORK_LIMIT
        + _ANCHORED_NOT_EXEMPT
        + [p for p, _ in _ENGINES_DIFFER]
        + _REGEX_REFUSES
        + _EMPTY_GROUPS
        + _OVER_THE_SIZE_CAP
        + _OVER_THE_LENGTH_CAP
        + _OVER_THE_SPAN_CAP
        + _OVER_THE_DEPTH_CAP
    )
    with monkeypatch.context() as patch:
        patch.setattr(keys_ingest.regex, "compile", never)
        for bad in refused:
            _refused(scope, [{"regex": bad, "key": "k", "value": "v"}], "corpus")
    assert regex.compile is real  # restored


def test_scope_path_rules_refuse_a_regex_the_matching_engine_refuses__ING_181__SEC_065(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """The last check is the `regex` library's compile: a rule that passes every other check
    and that `regex` refuses is refused as a regex that does not compile, never propagated. No
    real form is known that passes every check and that `regex` refuses (the forms `re` compiles
    and `regex` refuses are refused earlier as text the engines read differently), so a stub
    raises `regex.error` for one accepted rule."""
    import regex

    from retrellysrag.config import keys_ingest

    scope = "ingest.scope.path_rules"
    rule = {"regex": r"docs/v(?P<version>[0-9.]+)/", "key": "k", "value": "v"}
    real = regex.compile

    def refuses(pattern: str, *args: object, **kwargs: object) -> object:
        raise regex.error("refused by the stub")

    with monkeypatch.context() as patch:
        patch.setattr(keys_ingest.regex, "compile", refuses)
        for layer in ("user", "corpus"):
            expected = str(_refused(scope, [rule], layer).detail["expected"])
            assert expected == "list of tables whose regex compiles", expected
    assert regex.compile is real  # restored
    assert default_registry().validate(scope, [rule], "user") == [rule]


# The span cap (U15-J1): `re.compile` walks every code point a class range covers up to U+FFFF
# (`re._compiler._optimize_charset`), about 25 ns each, so the ranges of a path-rule regex's
# classes cover at most 262,144 code points together `[CAL]`, all a range covers above U+FFFF
# counting one; read from `re`'s parse, before `re.compile`. The first form is the review's: 1,364
# distinct ranges up to U+FFFF in 4,094 characters, 1.8 s in `re.compile`.
_WIDE = "".join(chr(0x100 + i) + "-\uffff" for i in range(1364))
_OVER_THE_SPAN_CAP = [
    f"[{_WIDE}]",
    f"(?i)[{_WIDE[: 3 * 1363]}]",  # 2.6 s
    r"[\x00-\uffff\x01-\uffff\x02-\uffff\x03-\uffff\x04-\x0a]",  # one over: 262,145
    r"[\x00-\U0010ffff\x01-\uffff\x02-\uffff\x03-\uffff\x04-\x09]",  # the part above counts one
    r"(?i)[^\x00-\uffff\x01-\uffff\x02-\uffff\x03-\uffff\x04-\x0a]",  # negated, case-folded
    r"(x[\u0100-\uffff\u0101-\uffff\u0102-\uffff\u0103-\uffff\u0104-\uffff])",  # in a group
    r"[\x00-\uffff]x[\x01-\uffff]y[\x02-\uffff]z[\x03-\uffff]w[\x04-\x0a]",  # over the classes
]
_WITHIN_THE_SPAN_CAP = [
    r"[\x00-\uffff\x01-\uffff\x02-\uffff\x03-\uffff\x04-\x09]",  # at the cap: 262,144
    r"(?i)[\x00-\uffff\x01-\uffff\x02-\uffff\x03-\uffff\x04-\x09]",
    r"[\u4e00-\u9fff][a-zA-Z0-9]+",
    "[" + "".join(f"\\U{0x10000 + i:08x}-\\U0010ffff" for i in range(180)) + "]",
    f"[{_WIDE[:3]}]",  # one wide range
]
_SPAN_SAYS = "character class ranges cover at most 262144 characters"


def test_scope_path_rules_refuse_class_ranges_over_the_span_cap__ING_181__SEC_065(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """A path-rule regex whose character class ranges cover more than 262,144 code points
    together, a range's part above U+FFFF counting one, is refused with the span cap's text before
    `re.compile` (which walks each code point: U15-J1), with or without (?i); five such rules in
    one value are refused at the first, `re.compile` never called on any. Regexes at the cap are
    kept. The refusal never echoes the regex (CFG-123)."""
    import regex

    from retrellysrag.config import keys_ingest

    registry = default_registry()
    scope = "ingest.scope.path_rules"
    five = [
        "[" + "".join(chr(0x100 + 1364 * k + i) + "-\uffff" for i in range(1364)) + "]"
        for k in range(5)
    ]
    refused = set(_OVER_THE_SPAN_CAP + five)
    real_re, real_regex = re.compile, regex.compile

    def guarded(pattern: object, *args: object, **kwargs: object) -> object:
        if isinstance(pattern, str) and pattern in refused:
            raise AssertionError(f"re.compile called before the span cap: {pattern[:20]!r}")
        return real_re(pattern, *args, **kwargs)  # type: ignore[call-overload]

    def never(pattern: str, *args: object, **kwargs: object) -> object:
        raise AssertionError("regex.compile called before the span cap")

    with monkeypatch.context() as patch:
        patch.setattr(keys_ingest.re, "compile", guarded)
        patch.setattr(keys_ingest.regex, "compile", never)
        for bad in _OVER_THE_SPAN_CAP:
            for layer in ("user", "corpus"):
                err = _refused(scope, [{"regex": bad, "key": "k", "value": "v"}], layer)
                expected = str(err.detail["expected"])
                assert _SPAN_SAYS in expected and "glob rule" in expected, (bad[:20], expected)
                assert bad not in err.message and bad not in str(err.detail)
        err = _refused(scope, [{"regex": p, "key": "k", "value": "v"} for p in five])
        assert _SPAN_SAYS in str(err.detail["expected"])
    assert re.compile is real_re and regex.compile is real_regex  # restored
    kept = [{"regex": p, "key": "k", "value": "v"} for p in _WITHIN_THE_SPAN_CAP]
    for layer in ("user", "corpus"):
        assert registry.validate(scope, kept, layer) == kept


# The nesting cap (U15-J2): groups nest at most 32 deep `[CAL]`, read from the text before any
# parse. The parsers recurse once or more per level (`regex`'s about three Python frames), so a
# deep rule could compile at write and raise `RecursionError` where it is matched from a deeper
# stack; within the cap every caller has hundreds of frames to spare. A class, an escaped
# parenthesis and a comment are no group.
_OVER_THE_DEPTH_CAP = [
    "(" * 33 + "a" + ")" * 33,
    "(?:" * 33 + "a" + ")" * 33,
    "(" * 330 + "a" + ")" * 330,  # the review's rule: accepted or not by the caller's stack
    "(?i:" * 17 + "(" * 16 + "a" + ")" * 33,
    "x" + "(?:a|" * 33 + "b" + ")" * 33,
    "(?x)" + "( " * 33 + "a" + ")" * 33,
    "".join(f"(?P<g{i}>" for i in range(33)) + "a" + ")" * 33,
    # Under (?x) the comment hides 20 closing parentheses, so the groups nest 33 deep; read
    # without (?x), only 20.
    "(?x)" + "(" * 20 + "#" + ")" * 20 + "\n" + "(" * 13 + "a" + ")" * 33,
]
_WITHIN_THE_DEPTH_CAP = [
    "(" * 32 + "a" + ")" * 32,
    "(?:" * 32 + "a" + ")" * 32,
    "".join(f"(?P<g{i}>" for i in range(32)) + "a" + ")" * 32,
    "(" * 32 + "a" + ")" * 32 + "(" * 32 + "b" + ")" * 32,  # depth, not count
    "[" + "(" * 40 + "]",
    "\\(" * 40,
    "(?#" + "(" * 40 + ")a",
]
_DEPTH_SAYS = "nests groups at most 32 deep"


def _at_depth(frames: int, call: Callable[[], object]) -> object:
    """``call()`` run ``frames`` Python frames below the caller."""
    return call() if frames <= 0 else _at_depth(frames - 1, call)


def test_scope_path_rules_refuse_groups_nested_past_the_cap__ING_181__SEC_065(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """A path-rule regex whose groups nest more than 32 deep is refused with the nesting cap's
    text before either engine parses it (U15-J2); regexes nested 32 deep are kept, and a class,
    an escaped parenthesis or a comment is no group. Acceptance does not depend on the caller's
    stack: half the recursion limit deeper, the same rules are kept and refused alike. The
    refusal never echoes the regex (CFG-123)."""
    import sys
    from re import _parser

    import regex

    from retrellysrag.config import keys_ingest

    registry = default_registry()
    scope = "ingest.scope.path_rules"
    refused = set(_OVER_THE_DEPTH_CAP)
    real_re, real_parse, real_regex = re.compile, _parser.parse, regex.compile

    def guarded(real: Callable[..., object]) -> Callable[..., object]:
        def call(pattern: object, *args: object, **kwargs: object) -> object:
            if isinstance(pattern, str) and pattern in refused:
                raise AssertionError(f"parsed before the nesting cap: {pattern[:20]!r}")
            return real(pattern, *args, **kwargs)

        return call

    with monkeypatch.context() as patch:
        patch.setattr(keys_ingest.re, "compile", guarded(real_re))
        patch.setattr(_parser, "parse", guarded(real_parse))
        patch.setattr(keys_ingest.regex, "compile", guarded(real_regex))
        for bad in _OVER_THE_DEPTH_CAP:
            for layer in ("user", "corpus"):
                err = _refused(scope, [{"regex": bad, "key": "k", "value": "v"}], layer)
                expected = str(err.detail["expected"])
                assert _DEPTH_SAYS in expected and "glob rule" in expected, (bad[:20], expected)
                assert bad not in err.message and bad not in str(err.detail)
        kept = [{"regex": p, "key": "k", "value": "v"} for p in _WITHIN_THE_DEPTH_CAP]
        assert registry.validate(scope, kept, "user") == kept
    assert re.compile is real_re and _parser.parse is real_parse and regex.compile is real_regex
    deep = sys.getrecursionlimit() // 2
    assert _at_depth(deep, lambda: registry.validate(scope, kept, "corpus")) == kept
    bad = [{"regex": _OVER_THE_DEPTH_CAP[0], "key": "k", "value": "v"}]
    with pytest.raises(RagError):
        _at_depth(deep, lambda: registry.validate(scope, bad, "corpus"))


# The length cap (U15-G1): a path-rule regex is at most 4,096 characters `[CAL]`, checked before
# either engine compiles it. It bounds what the size cap does not model: the parse and the scans
# of the checks, and a class's members (the review's `[<5,000 CJK characters>]{16000}`).
_OVER_THE_LENGTH_CAP = [
    "a" * 4097,
    f"[{_CJK}]{{16000}}",
    "(" * 5000,
    "docs/" * 820,
]
_WITHIN_THE_LENGTH_CAP = ["a" * 4096, f"[{_CJK[:4094]}]", "docs/" * 819 + "x"]
_LENGTH_SAYS = "regex is at most 4096 characters"


def test_scope_path_rules_refuse_regex_text_over_the_length_cap__ING_181__SEC_065(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """A path-rule regex longer than 4,096 characters is refused with the length cap's text
    before `re` or the `regex` library compiles it; regexes of 4,096 characters are kept. The
    refusal never echoes the regex (CFG-123)."""
    import regex

    from retrellysrag.config import keys_ingest

    registry = default_registry()
    scope = "ingest.scope.path_rules"
    real_re, real_regex = re.compile, regex.compile

    def never(pattern: object, *args: object, **kwargs: object) -> object:
        if isinstance(pattern, str) and len(pattern) > 4096:
            raise AssertionError("compiled before the length cap")
        return real_re(pattern, *args, **kwargs)  # type: ignore[call-overload]

    def never_regex(pattern: str, *args: object, **kwargs: object) -> object:
        raise AssertionError("regex.compile called before the length cap")

    with monkeypatch.context() as patch:
        patch.setattr(keys_ingest.re, "compile", never)
        patch.setattr(keys_ingest.regex, "compile", never_regex)
        for bad in _OVER_THE_LENGTH_CAP:
            for layer in ("user", "corpus"):
                err = _refused(scope, [{"regex": bad, "key": "k", "value": "v"}], layer)
                expected = str(err.detail["expected"])
                assert _LENGTH_SAYS in expected and "glob rule" in expected, expected
                assert bad not in err.message and bad not in str(err.detail)
    assert re.compile is real_re and regex.compile is real_regex  # restored
    kept = [{"regex": p, "key": "k", "value": "v"} for p in _WITHIN_THE_LENGTH_CAP]
    assert registry.validate(scope, kept, "corpus") == kept


def test_scope_path_rule_validation_leaves_the_regex_cache_alone__ING_181__SEC_065() -> None:
    """Validating a path rule compiles it with the `regex` library and throws the result away,
    so it does not enter that library's own cache of 500 compiled regexes (U15-G2): no process
    that validates keeps a compiled rule."""
    import uuid

    import regex
    import regex._main as regex_main

    registry = default_registry()
    scope = "ingest.scope.path_rules"
    pattern = f"docs/{uuid.uuid4().hex}/(?P<v>[a-z]+)"
    rule = [{"regex": pattern, "key": "k", "value": r"\g<v>"}]
    assert registry.validate(scope, rule, "corpus") == rule
    assert not any(pattern in key for key in list(regex_main._cache)), "kept in regex's cache"
    regex.compile(pattern, regex.VERSION0)  # the probe sees a cached compile
    assert any(pattern in key for key in list(regex_main._cache))
    regex.purge()


def test_tag_path_rules_refuse_other_fields_and_non_text__ING_183__CFG_121() -> None:
    """An `ingest.tags.path_rules` entry is a table whose only fields are `glob` (text) and
    `tags` (a list of text or one text); anything else is refused at write on every layer that
    takes the key (U15-F1). A TOML date, time or date-time is not text."""
    from datetime import date, datetime, time

    registry = default_registry()
    key = "ingest.tags.path_rules"
    ok = [
        {"glob": "docs/*", "tags": ["x", "y"]},
        {"glob": "a/*", "tags": "x, y; z"},
        {"glob": "b/*", "tags": []},
        {"glob": "c/*"},  # no tags: skipped and counted at extraction (ING-183)
        {"tags": ["x"]},  # no glob: likewise
    ]
    for layer in ("user", "corpus"):
        assert registry.validate(key, ok, layer) == ok
        assert registry.validate(key, [], layer) == []
    day = date(1979, 5, 27)
    for bad, says in (
        ([{"glob": "a", "tags": ["x"], "since": day}], "only fields"),
        ([{"glob": "a", "tags": ["x"], "extra": "y"}], "only fields"),
        ([{"glob": "a", "tag": ["x"]}], "only fields"),
        ([{"glob": "a", "tags": ["x"], "Glob": "b"}], "only fields"),
        ([{"glob": "a", "tags": day}], "tags"),
        ([{"glob": "a", "tags": [day]}], "tags"),
        ([{"glob": "a", "tags": ["x", 5]}], "tags"),
        ([{"glob": "a", "tags": [["x"]]}], "tags"),
        ([{"glob": "a", "tags": {"x": "y"}}], "tags"),
        ([{"glob": "a", "tags": time(12, 0)}], "tags"),
        ([{"glob": datetime(1979, 5, 27, 7, 32), "tags": ["x"]}], "glob"),
        ([{"glob": 5, "tags": ["x"]}], "glob"),
        # The registry's item-type check (a table) answers before the rule check does.
        (["docs/*"], "list of values"),
        ([{"glob": "a", "tags": ["x"]}, 5], "list of values"),
    ):
        for layer in ("user", "corpus"):
            err = _refused(key, bad, layer)
            expected = str(err.detail["expected"])
            assert says in expected, (bad, expected)
            if says == "only fields":
                assert "glob" in expected and "tags" in expected, expected


def test_tag_path_rules_with_a_toml_date_ignored_at_load__ING_183__CFG_110(
    data_home: Path,
) -> None:
    """The review's scenario (U15-F1): a stray TOML date in a tag rule is an invalid value at
    load, so it never reaches the processing fingerprint."""
    from retrellysrag.ingest.fingerprint import options_for
    from retrellysrag.ingest.formats import IngestSettings

    write_config(
        data_home,
        '[[ingest.tags.path_rules]]\nglob = "docs/*"\ntags = ["x"]\nsince = 1979-05-27\n'
        "[ingest.chunk]\ntarget_tokens = 400\n",
    )
    snap = ConfigService(data_home / "config.toml", default_registry(), NoticeLog()).snapshot()
    found = {(i.key, i.layer, i.reason) for i in snap.user_layer.ignored}
    assert found == {("ingest.tags.path_rules", "user", "invalid_value")}
    assert snap.get("ingest.tags.path_rules") == []
    assert snap.get("ingest.chunk.target_tokens") == 400
    options = options_for("markdown", frozenset(), IngestSettings.from_view(snap))
    assert options["ingest.tags.path_rules"] == []
    # A valid rule loads as written.
    write_config(data_home, '[[ingest.tags.path_rules]]\nglob = "docs/*"\ntags = "x; y"\n')
    snap = ConfigService(data_home / "config.toml", default_registry(), NoticeLog()).snapshot()
    assert snap.get("ingest.tags.path_rules") == [{"glob": "docs/*", "tags": "x; y"}]
    assert not list(snap.user_layer.ignored)


def test_pattern_key_unreadable_at_load_is_ignored_and_held__CFG_110(data_home: Path) -> None:
    """A stored allow-list whose regex no longer compiles is an invalid value at load: ignored,
    and, the key being restrictive, held (CFG-110, CFG-116)."""
    write_config(
        data_home,
        '[[ingest.secrets.allowlist]]\nreason = "r"\nregex = "("\n'
        "[ingest.chunk]\ntarget_tokens = 400\n",
    )
    svc = ConfigService(data_home / "config.toml", default_registry(), NoticeLog())
    snap = svc.snapshot()
    found = {(i.key, i.layer, i.reason) for i in snap.user_layer.ignored}
    assert found == {("ingest.secrets.allowlist", "user", "invalid_value")}
    assert snap.held("ingest.secrets.allowlist") is True
    assert snap.get("ingest.chunk.target_tokens") == 400


def _restrictive_names_from_spec() -> list[str]:
    for line in section_lines(CONFIG_SPEC, "### 6.1 "):
        if line.startswith("| Ingest security |"):
            return code_names(_cells(line)[1])
    raise AssertionError("the Ingest security row of section 6.1 is missing")


def _matches(pattern: str, key: str) -> bool:
    return key.startswith(pattern[:-1]) if pattern.endswith("*") else key == pattern


# The held value of each class S ingest key (CFG-116). Spec 12 states no held values for these
# keys; the table fixes the registry's choice so a loosened one fails: the strict direction where
# a key has one (mode `skip`, injection `flag`, no private hosts), nothing in a list, and the
# section 5.3 default of a number. It is not read from the registry (U4-F2).
EXPECTED_HELD_VALUES: dict[str, object] = {
    "ingest.url.allow_private": False,
    "ingest.secrets.mode": "skip",
    "ingest.secrets.allowlist": [],
    "ingest.secrets.rules.disabled": [],
    "ingest.secrets.rules.extra": [],
    "ingest.secrets.entropy.min_length": 20,
    "ingest.secrets.entropy.base64_min": 4.0,
    "ingest.secrets.entropy.hex_min": 3.0,
    "ingest.secrets.max_line_chars": 100000,
    "ingest.injection.mode": "flag",
    "ingest.injection.allow_paths": [],
    "ingest.limits.max_archive_bytes": 1024**3,
    "ingest.limits.max_archive_ratio": 100,
}


def test_security_keys_are_restrictive_with_held_values__CFG_116(data_home: Path) -> None:
    patterns = _restrictive_names_from_spec()
    assert "ingest.url.allow_private" in patterns and len(patterns) == 4
    registry = default_registry()
    restrictive = {s.key for s in INGEST_SPECS if s.restrictive}
    klass_s = {s.key for s in INGEST_SPECS if s.klass == "S"}
    from_spec = {s.key for s in INGEST_SPECS if any(_matches(p, s.key) for p in patterns)}
    # The table of section 6.1 and class S name the same keys, and each is flagged (CFG-116).
    assert restrictive == klass_s == from_spec
    assert len(restrictive) == 13
    # The expected table covers exactly those keys: a key added to or dropped from class S
    # shows here until its held value is written out.
    assert set(EXPECTED_HELD_VALUES) == klass_s
    # With a config file that does not parse, each takes its held value (CFG-112, CFG-116),
    # the value the spec states, and that value is itself valid for the key.
    write_config(data_home, "this is [not toml")
    snap = ConfigService(data_home / "config.toml", registry, NoticeLog()).snapshot()
    for key, expected in EXPECTED_HELD_VALUES.items():
        assert snap.held(key), key
        got = snap.get(key)
        assert got == expected and type(got) is type(expected), (key, got)
        assert registry.validate(key, got, "user") == expected, key
    # A key of another class is not held by a broken file.
    assert not snap.held("ingest.chunk.target_tokens")


def test_secret_scan_settings_agree_with_the_rule_set__SEC_060() -> None:
    """`security/secrets.py` reads `ingest.secrets.*` by these names and defaults (SEC-060,
    SEC-065); a key or default that drifts from `RuleSet` is caught here."""
    from retrellysrag.security.secrets import load_rules

    by_key = {s.key: s for s in INGEST_SPECS}
    fields = {
        "ingest.secrets.entropy.min_length": "entropy_min_length",
        "ingest.secrets.entropy.base64_min": "entropy_base64_min",
        "ingest.secrets.entropy.hex_min": "entropy_hex_min",
        "ingest.secrets.max_line_chars": "max_line_chars",
    }
    plain = load_rules()
    for key, field in fields.items():
        spec = by_key[key]
        assert getattr(plain, field) == spec.default, key
        assert type(getattr(plain, field)) is type(spec.default), key
        assert spec.klass == "S" and spec.restrictive, key
        # The loader reads exactly this key name.
        other = spec.default + (5 if spec.type == "int" else 1.5)  # type: ignore[operator]
        assert getattr(load_rules({key: other}), field) == other, key
        # CFG-102: at least 0. The registry and the loader agree on 0 (accepted) and on a
        # negative value (refused), so a value the registry takes is a value the scan loads.
        registry = default_registry()
        assert registry.validate(key, 0, "user") == 0, key
        assert getattr(load_rules({key: 0}), field) == 0, key
        with pytest.raises(RagError) as exc:
            registry.validate(key, -1, "user")
        assert exc.value.code == "CFG_VALUE_INVALID", key
        with pytest.raises(ValueError):
            load_rules({key: -1})
    # The list keys and the mode are read by their registry names too.
    rules = load_rules(
        {
            "ingest.secrets.allowlist": [{"reason": "r", "path_glob": "a/*"}],
            "ingest.secrets.rules.disabled": ["secret.jwt"],
            "ingest.secrets.rules.extra": [{"id": "x.y", "regex": "abc"}],
        }
    )
    assert rules.allowlist and rules.disabled == {"secret.jwt"} and rules.extra
    assert {
        "ingest.secrets.mode",
        "ingest.secrets.allowlist",
        "ingest.secrets.rules.disabled",
        "ingest.secrets.rules.extra",
    } <= set(by_key)


def test_key_specs_are_well_formed__CFG_100() -> None:
    for spec in INGEST_SPECS:
        assert isinstance(spec, KeySpec)
        assert spec.owner.startswith("spec "), spec.key
        assert "default" in spec.layers
        assert not isinstance(spec.default, Derived) or spec.type == "text", spec.key
    registry = default_registry()
    for spec in INGEST_SPECS:
        # A pattern key is looked up through a key it matches.
        key = spec.key.replace("<format_id>", "text")
        assert registry.lookup(key) is spec, spec.key


def test_default_excludes_are_those_of_the_matcher__ING_017() -> None:
    from retrellysrag.ingest.ignore import DEFAULT_EXCLUDES

    default = default_registry().lookup("ingest.ignore.default_excludes").default  # type: ignore[union-attr]
    assert default == _ing_017_excludes() == list(DEFAULT_EXCLUDES)


def test_pattern_validators_do_not_swallow_unknown_errors__CFG_103(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """The checks map the errors they know (a refusal of the loader, a pattern past what `re`
    holds) to `CFG_VALUE_INVALID`; any other error is a defect and propagates."""
    import types

    from retrellysrag.config import keys_ingest
    from retrellysrag.security import secrets

    def boom(*args: object, **kwargs: object) -> object:
        raise RuntimeError("a defect, not a refusal")

    registry = default_registry()
    with monkeypatch.context() as patch:
        patch.setattr(secrets, "load_rules", boom)
        for key in ("ingest.secrets.allowlist", "ingest.secrets.rules.extra"):
            with pytest.raises(RuntimeError):
                registry.validate(key, [{"id": "x", "regex": "a", "reason": "r"}], "user")
    stub = types.SimpleNamespace(compile=boom, error=re.error)
    with monkeypatch.context() as patch:
        patch.setattr(keys_ingest, "re", stub)
        with pytest.raises(RuntimeError):
            registry.validate("ingest.scope.path_rules", [{"regex": "a"}], "user")
    # Restored: the same values are checked normally again.
    assert registry.validate("ingest.scope.path_rules", [{"regex": "a"}], "user")
    assert registry.validate(
        "ingest.secrets.allowlist", [{"reason": "r", "path_glob": "a"}], "user"
    )


def _pin_key(format_id: str) -> str:
    return canonical_key(("ingest", "parsers", format_id))


def test_parser_pin_keys_accept_each_format_id__CFG_043__CFG_104(data_home: Path) -> None:
    """`ingest.parsers.<format_id>` (spec 03 section 20, ING-102): the placeholder matches a
    format id of spec 03 (CFG-043, CFG-104), read from ING-100 with `code:<language>` expanded
    by ING-117, and nothing else (T9-1)."""
    registry = default_registry()
    ids = ingest_format_ids()
    assert len(ids) == 32 and "code:python" in ids and "image" in ids
    spec = registry.lookup("ingest.parsers.text")
    assert spec is not None and spec.key == "ingest.parsers.<format_id>"
    assert spec.type == "text" and spec.layers == frozenset({"default", "user", "corpus"})
    for format_id in ids:
        key = _pin_key(format_id)
        assert registry.lookup(key) is spec, key
        assert registry.default_for(key, _NoValues()) == (None, "derived"), key  # unset
        for layer in ("user", "corpus"):
            assert registry.validate(key, "some-parser", layer) == "some-parser", key
        with pytest.raises(RagError) as exc:
            registry.validate(key, 5, "user")
        assert exc.value.code == "CFG_VALUE_INVALID", key
        with pytest.raises(RagError) as exc:
            registry.validate(key, "p", "project")
        assert exc.value.code == "CFG_KEY_NOT_WRITABLE", key
    # A segment that is not a format id of spec 03 is an unknown key: the case differs, the
    # language has no bundled grammar, the placeholder itself, a bare `code` prefix.
    for bad in ("PDF", "docx2", "code:cobol", "code", "code:", "code:<language>", "<format_id>"):
        key = _pin_key(bad)
        assert registry.lookup(key) is None, key
        with pytest.raises(RagError) as exc:
            registry.validate(key, "p", "user")
        assert exc.value.code == "CFG_KEY_UNKNOWN", key
    # The keys load from a config file; an unknown format id is ignored as an unknown key.
    write_config(
        data_home,
        '[ingest.parsers]\ntext = "fancy"\n"code:python" = "py"\nbogus = "x"\n',
    )
    snap = ConfigService(data_home / "config.toml", registry, NoticeLog()).snapshot()
    assert snap.get("ingest.parsers.text") == "fancy"
    assert snap.get(_pin_key("code:python")) == "py"
    assert snap.get("ingest.parsers.pdf") is None
    found = {(i.key, i.reason) for i in snap.user_layer.ignored}
    assert found == {("ingest.parsers.bogus", "unknown")}


def test_config_registry_imports_no_ingest_module_at_load__CFG_043() -> None:
    """The `<format_id>` check reads the format table when it runs, so loading the key
    registry imports nothing of `retrellysrag.ingest` (parsers, storage)."""
    path = REPO_ROOT / "src" / "retrellysrag" / "config" / "registry.py"
    tree = ast.parse(path.read_text(encoding="utf-8"))
    top_level = [node for node in tree.body if isinstance(node, ast.Import | ast.ImportFrom)]
    names = [
        (n.module or "") if isinstance(n, ast.ImportFrom) else a.name
        for n in top_level
        for a in (n.names if isinstance(n, ast.Import) else [n.names[0]])
    ]
    assert names and not [n for n in names if n.startswith("retrellysrag.ingest")]
