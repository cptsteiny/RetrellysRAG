"""Tests for the key registry and the M0 key set (M0 plan Task 8; spec 12 sections 3.4, 5.1, 6)."""

import re
from datetime import date

import pytest

from retrellysrag.config.keys_ingest import INGEST_SPECS
from retrellysrag.config.keys_m1 import M1_SPECS
from retrellysrag.config.registry import (
    CONFLICT_TYPES,
    ROLES,
    SWITCHES,
    Derived,
    KeyRegistry,
    KeySpec,
    default_registry,
)
from retrellysrag.model.errors import RagError
from tests.support import repo_parse, timing
from tests.support.key_fixtures import TEST_KEY_SPECS, registry_with_test_keys
from tests.support.spec_tables import (
    CONFIG_SPEC,
    M0_KEYS,
    P2_INGEST_KEYS,
    SPECS,
    STORAGE_SPEC,
    code_names,
    master_conflict_types,
    master_roles,
    master_switches,
    section_lines,
    table_rows,
)

# The keys registered so far: M0's and those M1 adds (`keys_m1` for P1, `keys_ingest` for P2;
# spec 12 section 13).
REGISTERED_KEYS = M0_KEYS | {s.key for s in M1_SPECS} | {s.key for s in INGEST_SPECS}
DATA_SPEC = SPECS / "01-data-model-and-provenance.md"


def _code(exc: pytest.ExceptionInfo[RagError]) -> str:
    return exc.value.code


# --- Spec table parsing -------------------------------------------------------------------


def _split_top(cell: str) -> list[str]:
    """Split a cell on commas that are outside parentheses and backticks."""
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


def _expand_keys(cell: str) -> list[str]:
    """A `.x` name takes the prefix of the name before it; a `.a.b` name whose first segment
    ends that prefix (`.rules.extra` after `ingest.secrets.rules.disabled`) replaces it."""
    names: list[str] = []
    prefix = ""
    for name in code_names(cell):
        if name.startswith("."):
            relative = name[1:]
            first = relative.split(".")[0]
            base = prefix
            if "." in relative and prefix.endswith(first + "."):
                base = prefix[: -len(first) - 1]
            names.append(base + relative)
        else:
            names.append(name)
            prefix = name.rsplit(".", 1)[0] + "."
    return names


def _parse_type(cell: str) -> tuple[str, tuple[str, ...] | None, str | None]:
    if cell.startswith("enum"):
        return "enum", tuple(code_names(cell)), None
    if cell == "list of text":
        return "list", None, "text"
    return cell, None, None


def _parse_default(token: str) -> tuple[str, bool]:
    """Default text without marks and comments, and whether it carries ``[LIT]``."""
    lit = "[LIT]" in token
    token = re.sub(r"`\[(LIT|CAL)\]`", "", token)
    token = re.sub(r"\((research|spec)[^)]*\)", "", token).strip()
    return token.strip("`").strip(), lit


@repo_parse.cached_on(CONFIG_SPEC)
def _spec_12_rows() -> dict[str, dict[str, object]]:
    rows: dict[str, dict[str, object]] = {}
    lines = [
        line
        for heading in ("### 5.1 ", "### 5.2 ", "### 5.3 ")
        for line in section_lines(CONFIG_SPEC, heading)
    ]
    for cells in table_rows(lines):
        if not cells[0].startswith("`"):
            continue  # the header rows of 5.2 and 5.3
        keys = _expand_keys(cells[0].split(" (")[0])
        if cells[1].startswith("enum"):
            types: list[tuple[str, tuple[str, ...] | None, str | None]] = [
                _parse_type(cells[1])
            ] * len(keys)
        else:
            types = [_parse_type(t) for t in _split_top(cells[1])]
            if len(types) == 1:
                types = types * len(keys)
        if cells[2].startswith("platform default"):
            defaults = [(cells[2], False)] * len(keys)
        elif cells[2].startswith("all reasons"):
            defaults = [(cells[2], False)] * len(keys)
        else:
            defaults = [_parse_default(t) for t in _split_top(cells[2])]
            # an owner's note on the value ("0 no limit", "derived") is not the default
            defaults = [(re.sub(r"\s*\([^)]*\)$", "", d), lit) for d, lit in defaults]
            if len(defaults) == 1:
                defaults = defaults * len(keys)
        layers = set(re.findall(r"\b[UCPQ]\b", cells[3].split("(")[0]))
        if not len(types) == len(keys) == len(defaults):
            # a row of a later milestone in a shape this parser does not read
            assert not set(keys) & REGISTERED_KEYS, cells
            continue
        for key, ty, de in zip(keys, types, defaults, strict=True):
            rows[key] = {
                "type": ty[0],
                "enum": ty[1],
                "item_type": ty[2],
                "default": de[0],
                "lit": de[1],
                "layers": layers,
                "class": cells[4],
                "aq": cells[5],
            }
    return rows


@repo_parse.cached_on(STORAGE_SPEC)
def _spec_02_rows() -> dict[str, tuple[str, str, bool]]:
    rows: dict[str, tuple[str, str, bool]] = {}
    for cells in table_rows(section_lines(STORAGE_SPEC, "## 20. ")):
        names = code_names(cells[0])
        if not names:  # the section's requirement rows (STO-199), not key rows
            continue
        key = names[0]
        default, lit = _parse_default(cells[2])
        rows[key] = (cells[1], default, lit)
    return rows


def _typed_default(type_: str, text: str) -> object:
    if type_ == "int":
        return int(text)
    if type_ == "number":
        return float(text)
    if type_ == "bool":
        return {"true": True, "false": False}[text]
    return text


# --- Vocabularies --------------------------------------------------------------------------


def test_vocabularies_match_master_spec__CFG_043() -> None:
    assert list(ROLES) == master_roles()
    assert list(SWITCHES) == master_switches()
    assert list(CONFLICT_TYPES) == master_conflict_types()


# --- Key lookup, placeholders, types -------------------------------------------------------


def test_case_and_placeholders__CFG_043() -> None:
    reg = registry_with_test_keys()
    assert reg.lookup("test.scalar") is not None
    assert reg.lookup("Test.scalar") is None
    assert reg.lookup("test.role.embed") is not None
    assert reg.lookup("test.role.nonsense") is None
    assert reg.lookup("test.table.limits") is not None
    assert reg.lookup("test.table.has space") is None  # <name> is a bare TOML key
    assert reg.lookup('test.table."has space"') is None
    assert reg.lookup("not a key at all") is None
    with pytest.raises(RagError) as exc:
        reg.validate("test.role.nonsense", "x", "user")
    assert _code(exc) == "CFG_KEY_UNKNOWN"
    with pytest.raises(RagError) as exc:
        reg.validate("Test.scalar", 1, "user")
    assert _code(exc) == "CFG_KEY_UNKNOWN"


def test_switch_and_type_placeholders__CFG_043() -> None:
    def make(key: str) -> KeySpec:
        return KeySpec(
            key=key,
            type="bool",
            default=False,
            basis="none",
            layers=frozenset({"default", "corpus"}),
            klass="T",
            aq=True,
            takes_effect="job",
        )

    reg = KeyRegistry([make("tiers.switches.<switch>"), make("conflicts.policy.<type>")])
    assert reg.lookup('tiers.switches."index.dense"') is not None
    assert reg.lookup("tiers.switches.index.dense") is None  # four segments
    assert reg.lookup('tiers.switches."no.such"') is None
    # CFG-041: conflicts.detection is the `conflicts` key, not a tiers.switches key.
    assert reg.lookup('tiers.switches."conflicts.detection"') is None
    assert reg.lookup("conflicts.policy.opinion") is not None
    assert reg.lookup("conflicts.policy.nope") is None


def test_placeholders_of_later_milestones_are_refused() -> None:
    # The `<corpus_id>` check applies from M1 with corpora (CFG-043, CFG-104); `<format_id>`
    # is checked since M1 P2 Task 15 (`test_keys_ingest.py`).
    for key in ("budgets.corpora.<corpus_id>.cap", "budgets.<no_such_placeholder>.cap"):
        with pytest.raises(ValueError):
            KeySpec(
                key=key,
                type="int",
                default=0,
                basis="CAL",
                layers=frozenset({"default", "user"}),
                klass="A",
                aq=False,
                takes_effect="call",
            )


def test_value_types__CFG_042() -> None:
    reg = registry_with_test_keys()
    five = reg.validate("test.scalar", 5.0, "user")
    assert five == 5 and type(five) is int
    assert reg.validate("test.date", "2026-11-20", "user") == date(2026, 11, 20)
    assert reg.validate("test.date", date(2026, 11, 20), "user") == date(2026, 11, 20)
    with pytest.raises(RagError) as exc:
        reg.validate("test.scalar", None, "user")
    assert _code(exc) == "CFG_VALUE_INVALID"
    assert reg.validate("test.list", ["a", "b"], "user") == ["a", "b"]
    assert reg.validate("test.table.limits", {"max": 7}, "user") == {"max": 7}


@pytest.mark.parametrize(
    ("key", "value", "expected_has"),
    [
        ("test.scalar", "5", "integer"),
        ("test.scalar", 5.5, "integer"),
        ("data.sqlite.read_txn_max_s", True, "number"),
        ("test.list", [1], "text"),
        ("test.list", "a", "list"),
        ("test.enum", "c", "a"),
        ("test.table.limits", {"max": "x"}, "integer"),
        ("data.allow_unsafe_paths", 1, "boolean"),
        ("data.home", 5, "text"),
    ],
)
def test_strict_types__CFG_101(key: str, value: object, expected_has: str) -> None:
    reg = registry_with_test_keys()
    with pytest.raises(RagError) as exc:
        reg.validate(key, value, "user")
    assert _code(exc) == "CFG_VALUE_INVALID"
    assert expected_has in str(exc.value.detail["expected"])
    assert exc.value.retryable is False
    assert repr(value) not in exc.value.message


def test_enum_values_are_exact__CFG_101() -> None:
    reg = default_registry()
    assert reg.validate("data.sqlite.synchronous", "FULL", "user") == "FULL"
    for bad in ("full", "Normal", "EXTRA", ""):
        with pytest.raises(RagError) as exc:
            reg.validate("data.sqlite.synchronous", bad, "user")
        assert _code(exc) == "CFG_VALUE_INVALID"


def test_default_ranges__CFG_102() -> None:
    reg = default_registry()
    for key, bad in [
        ("data.worker.heartbeat_s", timing.NEGATIVE_S),
        ("data.sqlite.busy_timeout_ms", -1),
        ("data.check.sample_pct", 101),
        ("data.check.sample_pct", -1),
        ("data.text.compression_level", 10),
        ("data.sqlite.read_txn_max_s", float("inf")),
        ("data.sqlite.read_txn_max_s", float("nan")),
        ("data.sqlite.read_txn_max_s", -0.5),
    ]:
        with pytest.raises(RagError) as exc:
            reg.validate(key, bad, "user")
        assert _code(exc) == "CFG_VALUE_INVALID", (key, bad)
    assert reg.validate("data.check.sample_pct", 0, "user") == 0
    assert reg.validate("data.check.sample_pct", 100, "user") == 100
    assert reg.validate("data.text.compression_level", 9, "user") == 9
    assert reg.validate("data.sqlite.read_txn_max_s", 1.5, "user") == 1.5
    assert reg.validate("data.sqlite.read_txn_max_s", 2, "user") == 2


def test_cross_key_rule_on_effective_values__CFG_103() -> None:
    reg = registry_with_test_keys()

    class View:
        def __init__(self, values: dict[str, object]) -> None:
            self.values = values

        def get(self, key: str) -> object:
            return self.values.get(key)

    view = View({"test.scalar": 5, "test.table.limits": {"max": 7}})
    # The rule reads the value the write would produce, and the others as they are.
    assert reg.validate("test.scalar", 7, "user", view=view) == 7
    with pytest.raises(RagError) as exc:
        reg.validate("test.scalar", 8, "user", view=view)
    assert _code(exc) == "CFG_VALUE_INVALID"
    assert "max of test.table.limits" in str(exc.value.detail["expected"])
    # The other side of the rule: lowering the limit under the scalar is refused.
    assert reg.validate("test.table.limits", {"max": 5}, "user", view=view) == {"max": 5}
    with pytest.raises(RagError) as exc:
        reg.validate("test.table.limits", {"max": 4}, "user", view=view)
    assert _code(exc) == "CFG_VALUE_INVALID"
    # Without a view the registry's own defaults stand in for the other values.
    assert reg.validate("test.scalar", 1000, "user") == 1000


def test_placeholder_segments_checked__CFG_104() -> None:
    reg = registry_with_test_keys()
    with pytest.raises(RagError) as exc:
        reg.validate("test.role.not_a_role", "x", "user")
    assert _code(exc) == "CFG_KEY_UNKNOWN"
    assert reg.validate("test.role.judge", "x", "user") == "x"
    # <corpus_id> patterns are not registered in M0.
    assert not any("<corpus_id>" in s.key for s in default_registry().keys())


def test_allowed_layers__CFG_002() -> None:
    reg = registry_with_test_keys()
    assert reg.validate("test.user_only", 3, "user") == 3
    for layer in ("corpus", "project", "call", "default"):
        with pytest.raises(RagError) as exc:
            reg.validate("test.user_only", 3, layer)  # type: ignore[arg-type]
        assert _code(exc) == "CFG_KEY_NOT_WRITABLE"
        assert exc.value.detail["reason"] == "layer"
        assert exc.value.retryable is False
    # layer_values narrows the values of one layer (CFG-039).
    assert reg.validate("test.narrow", "z", "user") == "z"
    assert reg.validate("test.narrow", "y", "project") == "y"
    with pytest.raises(RagError) as exc:
        reg.validate("test.narrow", "z", "project")
    assert _code(exc) == "CFG_VALUE_INVALID"
    # Keys of M0 are held at default and user only.
    with pytest.raises(RagError) as exc:
        default_registry().validate("data.worker.lapse_s", timing.RACE_LAPSE_S, "corpus")
    assert _code(exc) == "CFG_KEY_NOT_WRITABLE"


def test_derived_default__CFG_014() -> None:
    reg = registry_with_test_keys()
    spec = reg.lookup("test.derived")
    assert spec is not None and isinstance(spec.default, Derived)

    class View:
        def get(self, key: str) -> object:
            assert key == "test.scalar"
            return 5

    assert reg.default_for("test.derived", View()) == (10, "derived")
    assert reg.default_for("test.scalar", View()) == (5, "default")
    with pytest.raises(KeyError):
        reg.default_for("nope", View())


def test_unknown_key_suggestions__CFG_121() -> None:
    reg = default_registry()
    with pytest.raises(RagError) as exc:
        reg.validate("data.worker.heartbeat", 3, "user")
    assert _code(exc) == "CFG_KEY_UNKNOWN"
    assert exc.value.retryable is False
    suggestions = exc.value.detail["suggestions"]
    assert isinstance(suggestions, list) and 1 <= len(suggestions) <= 3
    assert suggestions[0] == "data.worker.heartbeat_s"
    assert reg.suggestions("data.sqlite.synchronus", n=1) == ["data.sqlite.synchronous"]
    assert reg.suggestions("zzzzzzzz") == []


def test_unparseable_key_is_unknown__CFG_121() -> None:
    with pytest.raises(RagError) as exc:
        default_registry().validate("a..b", 1, "user")
    assert _code(exc) == "CFG_KEY_UNKNOWN"


# --- Registry content ----------------------------------------------------------------------


def test_registry_records_fields__CFG_100() -> None:
    """What the registry holds for each key. The rules the constructor enforces (a `default`
    layer, a held value on a restrictive key) are planted in
    `test_registry_rejects_inconsistent_specs__CFG_100`; the fields that are only types are
    checked here, on the real keys."""
    reg = registry_with_test_keys()
    specs = reg.keys()
    assert {s.key for s in specs} >= M0_KEYS
    for s in specs:
        assert s.type in {"bool", "int", "number", "text", "enum", "date", "list", "table"}
        assert s.default is not None or s.type == "date", s.key
        assert s.klass in set("ABSTFLPV"), s.key
        assert s.takes_effect in {"connection", "job", "restart", "call"}, s.key
        assert isinstance(s.aq, bool)
        assert s.owner
    restrictive = reg.lookup("test.restrictive")
    assert restrictive is not None and restrictive.restrictive and restrictive.held_value is True


def test_registry_rejects_inconsistent_specs__CFG_100() -> None:
    base = dict(
        type="int",
        default=1,
        basis="CAL",
        layers=frozenset({"default", "user"}),
        klass="A",
        aq=False,
        takes_effect="call",
    )
    with pytest.raises(ValueError):  # a layer set without `default`
        KeySpec(key="a.b", **{**base, "layers": frozenset({"user"})})  # type: ignore[arg-type]
    with pytest.raises(ValueError):  # a numeric default needs LIT or CAL (MST-026)
        KeySpec(key="a.b", **{**base, "basis": "none"})  # type: ignore[arg-type]
    with pytest.raises(ValueError):  # a default that does not parse in its type
        KeyRegistry([KeySpec(key="a.b", **{**base, "default": "x"})])  # type: ignore[arg-type]
    good = KeySpec(key="a.b", **base)  # type: ignore[arg-type]
    with pytest.raises(ValueError):  # a duplicate key
        KeyRegistry([good, good])
    with pytest.raises(ValueError):  # an enum without values
        KeySpec(key="a.c", **{**base, "type": "enum", "default": "q", "basis": "none"})  # type: ignore[arg-type]
    with pytest.raises(ValueError):  # a restrictive key with no held value (CFG-116)
        KeySpec(
            key="a.d",
            **{**base, "type": "bool", "default": False, "basis": "none", "restrictive": True},
        )  # type: ignore[arg-type]


def test_registry_matches_spec_12__CFG_905() -> None:
    reg = default_registry()
    rows = _spec_12_rows()
    keys = {s.key for s in reg.keys()}
    assert keys == REGISTERED_KEYS
    # Registry and section 5 agree for the registered set; the other rows belong to later
    # milestones or phases (spec 12 section 13) and are not in the registry yet.
    assert keys <= set(rows)
    by_key = {s.key: s for s in reg.keys()}  # a pattern key (`<format_id>`) is not a lookup key
    for key in sorted(keys):
        spec = by_key.get(key)
        row = rows[key]
        assert spec is not None
        if key in P2_INGEST_KEYS:
            continue  # rows of shapes this parser does not read: `test_keys_ingest.py` checks them
        assert spec.type == row["type"], key
        if row["enum"] is not None:
            assert spec.enum == row["enum"], key
        assert {_layer_letter(layer) for layer in spec.layers - {"default"}} == row["layers"], key
        assert spec.klass == row["class"], key
        assert ("y" if spec.aq else "n") == row["aq"], key
        if isinstance(spec.default, Derived) and spec.type == "text":
            assert spec.default.rule == row["default"], key
        elif isinstance(spec.default, Derived):  # a number shown with "(derived)"
            assert spec.default.rule.startswith(f"{row['default']} ("), key
        else:
            # Every LIT and CAL default parses in its type and equals the row.
            assert spec.default == _typed_default(spec.type, str(row["default"])), key
            assert not isinstance(spec.default, Derived)


def _layer_letter(layer: str) -> str:
    return {"user": "U", "corpus": "C", "project": "P", "call": "Q"}[layer]


def test_spec_02_keys_present_in_spec_12__CFG_060() -> None:
    rows_12 = _spec_12_rows()
    rows_02 = _spec_02_rows()
    reg = default_registry()
    for key in sorted(M0_KEYS):
        assert key in rows_02, f"{key} missing from spec 02 section 20"
        assert key in rows_12, f"{key} missing from spec 12 section 5.1"
        type_02, default_02, lit_02 = rows_02[key]
        assert type_02 == rows_12[key]["type"], key
        assert default_02 == rows_12[key]["default"], key
        assert lit_02 == rows_12[key]["lit"], key
        assert reg.lookup(key) is not None
    # Every spec 02 key that spec 12 section 13 puts in M0 is registered.
    in_registry = {s.key for s in reg.keys()}
    for key in rows_02:
        if key.startswith("data.") and key in M0_KEYS:
            assert key in in_registry


@repo_parse.cached_on(DATA_SPEC)
def _spec_01_rows() -> dict[str, tuple[str, str, bool]]:
    """Key rows of spec 01 section 14, with its `integer` written as `int`."""
    rows: dict[str, tuple[str, str, bool]] = {}
    for cells in table_rows(section_lines(DATA_SPEC, "## 14. ")):
        names = code_names(cells[0])
        if not names or "." not in names[0]:
            continue
        default, lit = _parse_default(cells[2])
        rows[names[0]] = ({"integer": "int"}.get(cells[1], cells[1]), default, lit)
    return rows


def test_owner_table_decides__CFG_061() -> None:
    reg = default_registry()
    rows_02 = {**_spec_02_rows(), **_spec_01_rows()}
    for spec in reg.keys():
        assert re.search(r"spec (01|02|12) section", spec.owner), spec.key
        if spec.key in P2_INGEST_KEYS:
            continue  # owned by specs 01, 03 and 15: `test_keys_ingest.py` reads those tables
        type_02, default_02, _ = rows_02[spec.key]
        assert spec.type == type_02, spec.key
        if isinstance(spec.default, Derived):
            assert spec.default.rule == default_02, spec.key
        else:
            assert spec.default == _typed_default(spec.type, default_02), spec.key


def test_validation_table__CFG_906() -> None:
    reg = registry_with_test_keys()
    before = [(s.key, s.default) for s in reg.keys()]
    table = [
        # key, value, layer, code
        ("data.sqlite.busy_timeout_ms", "30000", "user", "CFG_VALUE_INVALID"),  # type, class A
        ("data.sqlite.busy_timeout_ms", -5, "user", "CFG_VALUE_INVALID"),  # range
        ("data.sqlite.synchronous", "OFF", "user", "CFG_VALUE_INVALID"),  # enum
        ("data.sqlite.synchronus", "FULL", "user", "CFG_KEY_UNKNOWN"),  # unknown
        ("data.home", 12, "user", "CFG_VALUE_INVALID"),  # type, class L
        ("data.home", "x", "corpus", "CFG_KEY_NOT_WRITABLE"),  # layer, class L
        ("test.restrictive", "yes", "user", "CFG_VALUE_INVALID"),  # type, class S (test-only)
        ("test.role.bogus", "x", "user", "CFG_KEY_UNKNOWN"),  # placeholder
        ("test.enum", "c", "user", "CFG_VALUE_INVALID"),  # enum, test-only
        ("test.table.a b", {}, "user", "CFG_KEY_UNKNOWN"),  # placeholder <name>
    ]
    for key, value, layer, code in table:
        with pytest.raises(RagError) as exc:
            reg.validate(key, value, layer)  # type: ignore[arg-type]
        assert exc.value.code == code, (key, value, layer)
        assert exc.value.retryable is False
        assert exc.value.hint
        assert len(exc.value.message) <= 300
        if code == "CFG_VALUE_INVALID":
            assert "expected" in exc.value.detail
        if code == "CFG_KEY_UNKNOWN":
            assert "suggestions" in exc.value.detail
    # No layer changes: validation is pure.
    assert [(s.key, s.default) for s in reg.keys()] == before
    mutable = ["a", 1]
    with pytest.raises(RagError):
        reg.validate("test.list", mutable, "user")
    assert mutable == ["a", 1]


def test_numeric_defaults_are_labelled__MST_026() -> None:
    reg = default_registry()
    rows = _spec_12_rows()
    for spec in reg.keys():
        numeric = spec.type in ("int", "number")  # a derived count is labelled too
        if numeric:
            assert spec.basis in {"LIT", "CAL"}, spec.key
            assert (spec.basis == "LIT") == bool(rows[spec.key]["lit"]), spec.key
        else:
            assert spec.basis == "none", spec.key
    assert reg.lookup("data.sqlite.busy_timeout_ms").basis == "LIT"  # type: ignore[union-attr]
    assert reg.lookup("data.worker.lapse_s").basis == "CAL"  # type: ignore[union-attr]


def test_test_keys_are_not_in_the_default_registry() -> None:
    names = {s.key for s in default_registry().keys()}
    assert not any(s.key in names for s in TEST_KEY_SPECS)
    assert not any(n.startswith("test.") for n in names)
