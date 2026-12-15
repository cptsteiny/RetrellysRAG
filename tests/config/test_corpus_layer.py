"""The corpus configuration layer (M1 P1 Task 6; spec 12 sections 2, 4, 11; spec 07 section 5).

Requirements: CFG-003, CFG-006, CFG-035 to CFG-038, CFG-352, and STO-053's M1 part (an
`index.lexical` settings write discards a keyword rebuild, STO-283, RR-7). Test-only keys are
declared here, as `tests/support/key_fixtures.py` does in M0: P1 registers neither
the embed assignment keys nor the switch keys (P3 does); `ingest.chunk.tokenizer` is a real key
since P2 (`keys_ingest`).

`CorpusSettings` never opens or commits a transaction: each test writes inside
`store.write(...)` itself.
"""

from __future__ import annotations

import logging
import sqlite3
from collections.abc import Iterator
from pathlib import Path

import pytest

from retrellysrag.config.corpus_layer import (
    CORPUS_BARRED_PREFIXES,
    FIXED_KEYS,
    META_KEYS,
    affects_queries,
    check_corpus_write,
    corpus_layer,
    corpus_notices,
)
from retrellysrag.config.registry import (
    CrossKeyRule,
    EffectiveView,
    KeyRegistry,
    KeySpec,
    default_registry,
)
from retrellysrag.config.resolver import ConfigSnapshot
from retrellysrag.config.userfile import IgnoredKey, LoadedLayer, parse_user_bytes
from retrellysrag.model.errors import RagError, lookup
from retrellysrag.model.records import CorpusMeta, CorpusRecord
from retrellysrag.storage import corpus as corpus_module
from retrellysrag.storage.copy import CopyOptions, copy_consistent
from retrellysrag.storage.corpus import SqliteCorpusStore
from retrellysrag.storage.settings import CorpusSettings
from tests.support.store_fixtures import make_corpus, make_registry

_UC = frozenset({"default", "user", "corpus"})
_OWNER = "tests (M1 P1 Task 6 test-only key)"
LEXICAL = 'tiers.switches."index.lexical"'
SECRET_VALUE = "VALUE-MUST-NOT-APPEAR"


def _pair_holds(view: EffectiveView) -> bool:
    low, high = view.get("t6.pair.low"), view.get("t6.pair.high")
    return not (isinstance(low, int) and isinstance(high, int)) or low <= high


PAIR_RULE = CrossKeyRule(
    keys=("t6.pair.low", "t6.pair.high"),
    holds=_pair_holds,
    expected="t6.pair.low is at most t6.pair.high",
    owner=_OWNER,
)


def _spec(key: str, type_: str, default: object, **kw: object) -> KeySpec:
    kw.setdefault("layers", _UC)
    kw.setdefault("klass", "A")
    kw.setdefault("aq", False)
    kw.setdefault("takes_effect", "call")
    numeric = isinstance(default, int | float) and not isinstance(default, bool)
    kw.setdefault("basis", "CAL" if numeric else "none")
    kw.setdefault("owner", _OWNER)
    return KeySpec(key=key, type=type_, default=default, **kw)  # type: ignore[arg-type]


T6_SPECS: tuple[KeySpec, ...] = (
    _spec("t6.query", "int", 1, aq=True),  # Aq y
    _spec("t6.plain", "int", 2),  # Aq n
    _spec("t6.weights", "table", {"a": 1, "b": 1, "c": 1}, item_type="int"),
    _spec("t6.user_only", "int", 3, layers=frozenset({"default", "user"})),
    _spec("t6.restrictive", "bool", False, restrictive=True, held_value=True, klass="S"),
    _spec("t6.pair.low", "int", 1, rules=(PAIR_RULE,)),
    _spec("t6.pair.high", "int", 10, rules=(PAIR_RULE,)),
    _spec("models.assign.embed.provider", "text", "", aq=True, klass="T"),
    _spec("models.assign.embed.model", "text", "", aq=True, klass="T"),
    _spec("tiers.switches.<switch>", "bool", True, aq=True),
    # Keys under the barred prefixes that would allow the corpus layer (CFG-036).
    _spec("privacy.cloud_permission", "bool", False),
    _spec("budgets.t6.cap", "int", 0),
    _spec("access.t6.flag", "bool", False),
    _spec("providers.t6.endpoint", "text", ""),
)

REG = KeyRegistry([*default_registry().keys(), *T6_SPECS])


def user_snapshot(toml: str = "") -> ConfigSnapshot:
    return ConfigSnapshot(REG, parse_user_bytes(toml.encode("utf-8"), REG))


META = CorpusMeta(
    corpus_uid="0190a000-0000-7000-8000-000000000001",
    corpus_id="alpha",
    schema_version=2,
    min_compatible_version=1,
    created_at="2026-12-01T00:00:00.000Z",
)


def layer_of(rows: list[tuple[str, str]], corpus_id: str = "alpha") -> LoadedLayer:
    return corpus_layer(rows, corpus_id=corpus_id, meta=META, registry=REG)


class Boom(Exception):
    pass


@pytest.fixture
def env(data_home: Path) -> Iterator[tuple[SqliteCorpusStore, CorpusRecord, object]]:
    reg, cfg = make_registry(data_home)
    record = make_corpus(reg, "alpha")  # a copy of the corpus template
    store = SqliteCorpusStore.open(record, "write", cfg)
    try:
        yield store, record, (reg, cfg)
    finally:
        store.close()


def _rows(store: SqliteCorpusStore) -> list[tuple[str, str]]:
    with store.read() as txn:
        return CorpusSettings(store, registry=REG).rows(txn)


def _plant(store: SqliteCorpusStore, key: str, value_json: str) -> None:
    with store.write(name="plant") as txn:
        txn.execute(
            "INSERT INTO corpus_settings (key, value_json, updated_at) VALUES (?, ?, ?)",
            (key, value_json, "2026-12-01T00:00:00.000Z"),
        )


def _set(store: SqliteCorpusStore, key: str, value_json: str) -> None:
    with store.write(name="settings") as txn:
        CorpusSettings(store, registry=REG).set(txn, key, value_json)


def _layer_from_store(store: SqliteCorpusStore, corpus_id: str) -> LoadedLayer:
    settings = CorpusSettings(store, registry=REG)
    with store.read() as txn:
        rows, facts = settings.rows(txn), settings.facts(txn)
    return corpus_layer(rows, corpus_id=corpus_id, meta=store.meta(), facts=facts, registry=REG)


# --- CFG-003 ---------------------------------------------------------------------------------


def test_corpus_layer_applies_only_to_named_corpus__CFG_003() -> None:
    snap = user_snapshot("[t6]\nquery = 5\nuser_only = 7\n[t6.weights]\nb = 3\n")
    layer_a = layer_of(
        [("t6.query", "11"), ("t6.user_only", "99"), ("t6.weights", '{"a": 9}')], "alpha"
    )
    layer_b = layer_of([("t6.query", "22")], "beta")

    snap_a, snap_b = snap.with_corpus(layer_a), snap.with_corpus(layer_b)
    assert (snap_a.get("t6.query"), snap_a.source("t6.query")) == (11, "corpus")
    assert (snap_b.get("t6.query"), snap_b.source("t6.query")) == (22, "corpus")
    assert (snap.get("t6.query"), snap.source("t6.query")) == (5, "user")
    # A user-only key in A's rows is ignored as wrong_layer; both corpora see the user value.
    assert IgnoredKey("t6.user_only", "corpus", "wrong_layer") in layer_a.ignored
    assert "t6.user_only" not in layer_a.values
    assert snap_a.get("t6.user_only") == snap_b.get("t6.user_only") == 7
    assert snap_a.source("t6.user_only") == "user"
    # A table set to one leaf in A merges with the user layer's leaf and the default's (CFG-012).
    assert snap_a.get("t6.weights") == {"a": 9, "b": 3, "c": 1}
    assert snap_a.source("t6.weights") == "corpus"
    assert snap_b.get("t6.weights") == {"a": 1, "b": 3, "c": 1}
    # The base snapshot is unchanged by either.
    assert snap.get("t6.weights") == {"a": 1, "b": 3, "c": 1}


# --- CFG-006 ---------------------------------------------------------------------------------


def test_corpus_layer_read_in_query_snapshot__CFG_003__CFG_006(env) -> None:  # type: ignore[no-untyped-def]
    writer, record, (_reg, cfg) = env
    reader = SqliteCorpusStore.open(record, "read", cfg)
    try:
        settings = CorpusSettings(reader, registry=REG)
        with reader.read() as txn:
            before = settings.rows(txn)
            _set(writer, "t6.query", "4")  # another store commits during the read
            after = settings.rows(txn)
        assert before == after == []
        with reader.read() as txn:
            assert settings.rows(txn) == [("t6.query", "4")]
    finally:
        reader.close()


# --- CFG-035 ---------------------------------------------------------------------------------


def test_corpus_settings_rows_are_the_layer__CFG_035(env) -> None:  # type: ignore[no-untyped-def]
    store, _record, _ = env
    with store.read() as txn:
        cols = [r[1] for r in txn.query("PRAGMA table_info(corpus_settings)")]
    assert cols == ["key", "value_json", "updated_at"]

    snap = user_snapshot("[t6]\nplain = 6\n")
    assert snap.with_corpus(_layer_from_store(store, "alpha")).source("t6.plain") == "user"

    # A switch key given with literal quotes is stored in its canonical form (CFG-040).
    _set(store, "tiers.switches.'index.lexical'", "false")
    _set(store, "t6.weights", '{ "b" : 4 }')
    _set(store, "t6.plain", "8.0")  # an integral float is an integer (CFG-042)
    with store.read() as txn:
        stored = txn.query("SELECT key, value_json, updated_at FROM corpus_settings ORDER BY key")
    assert [(k, v) for k, v, _ in stored] == [
        ("t6.plain", "8"),
        ("t6.weights", '{"b":4}'),
        (LEXICAL, "false"),
    ]
    assert all(len(u) == 24 and u.endswith("Z") for _, _, u in stored)

    layered = snap.with_corpus(_layer_from_store(store, "alpha"))
    assert (layered.get("t6.plain"), layered.source("t6.plain")) == (8, "corpus")
    assert layered.get(LEXICAL) is False

    with store.write(name="settings") as txn:
        assert CorpusSettings(store, registry=REG).unset(txn, "t6.plain") is True
        assert CorpusSettings(store, registry=REG).unset(txn, "t6.plain") is False
    layered = snap.with_corpus(_layer_from_store(store, "alpha"))
    assert (layered.get("t6.plain"), layered.source("t6.plain")) == (6, "user")


# --- CFG-036 ---------------------------------------------------------------------------------


@pytest.mark.parametrize(
    "key",
    ["privacy.cloud_permission", "budgets.t6.cap", "access.t6.flag", "providers.t6.endpoint"],
)
def test_corpus_layer_holds_no_machine_or_security_data__CFG_036(env, key: str) -> None:  # type: ignore[no-untyped-def]
    store, _record, _ = env
    assert any(key.startswith(p.rstrip(".")) for p in CORPUS_BARRED_PREFIXES)
    assert REG.lookup(key) is not None and "corpus" in REG.lookup(key).layers  # type: ignore[union-attr]
    value = {"bool": "true", "int": "5", "text": '"x"'}[REG.lookup(key).type]  # type: ignore[union-attr]
    epoch = store.epoch().epoch
    with pytest.raises(RagError) as err, store.write(name="settings") as txn:
        CorpusSettings(store, registry=REG).set(txn, key, value)
    assert err.value.code == "CFG_KEY_NOT_WRITABLE"
    assert _rows(store) == []
    assert store.epoch().epoch == epoch

    # A row planted with SQL is ignored as wrong_layer.
    _plant(store, key, value)
    layer = _layer_from_store(store, "alpha")
    assert IgnoredKey(key, "corpus", "wrong_layer") in layer.ignored
    assert key not in layer.values


def test_copy_keeps_every_corpus_settings_row__CFG_036(env, tmp_path: Path) -> None:  # type: ignore[no-untyped-def]
    store, _record, _ = env
    _set(store, "t6.query", "3")
    _plant(store, "future.unknown.key", '{"x": 1}')
    dest = tmp_path / "copy.db"
    copy_consistent(store, dest, CopyOptions())
    conn = sqlite3.connect(dest)
    try:
        copied = conn.execute("SELECT key, value_json FROM corpus_settings ORDER BY key").fetchall()
    finally:
        conn.close()
    assert copied == [("future.unknown.key", '{"x": 1}'), ("t6.query", "3")]


# --- CFG-037 ---------------------------------------------------------------------------------


def test_fixed_and_meta_facts_read_only__CFG_037(env) -> None:  # type: ignore[no-untyped-def]
    store, _record, _ = env
    assert set(FIXED_KEYS) == {"ingest.chunk.tokenizer", "corpus_uid"}
    assert set(META_KEYS) == {"models.assign.embed.provider", "models.assign.embed.model"}
    epoch = store.epoch().epoch
    for key in ("ingest.chunk.tokenizer", "corpus_uid"):
        with pytest.raises(RagError) as err, store.write(name="settings") as txn:
            CorpusSettings(store, registry=REG).set(txn, key, '"other"')
        assert err.value.code == "COR_KEY_FIXED"
        assert err.value.retryable is False
    for key in META_KEYS:
        with pytest.raises(RagError) as err, store.write(name="settings") as txn:
            CorpusSettings(store, registry=REG).set(txn, key, '"other"')
        assert err.value.code == "CFG_KEY_NOT_WRITABLE"
        assert err.value.detail["owner"] == "model_assign"
    assert _rows(store) == []
    assert store.epoch().epoch == epoch

    definition = lookup("COR_KEY_FIXED")
    assert (definition.kind, definition.retryable) == ("error", False)
    assert "new corpus" in definition.hint

    # The facts of `corpus_meta` show as read-only entries of layer corpus.
    with store.write(name="plant") as txn:
        txn.execute(
            "INSERT OR REPLACE INTO corpus_meta (key, value) VALUES ('sizing_tokenizer', 'tok-a'),"
            ' (\'embed_assignment\', \'{"provider": "local", "model": "m-1"}\')'
        )
    with store.read() as txn:
        facts = CorpusSettings(store, registry=REG).facts(txn)
    assert facts == {
        "sizing_tokenizer": "tok-a",
        "embed_assignment": '{"provider": "local", "model": "m-1"}',
    }
    # A planted row of each of the three keys is ignored as wrong_layer; the facts win.
    for key in ("ingest.chunk.tokenizer", *META_KEYS):
        _plant(store, key, '"planted"')
    layer = _layer_from_store(store, "alpha")
    for key in ("ingest.chunk.tokenizer", *META_KEYS):
        assert IgnoredKey(key, "corpus", "wrong_layer") in layer.ignored
    snap = user_snapshot('[models.assign.embed]\nprovider = "user-p"\n').with_corpus(layer)
    assert (snap.get("ingest.chunk.tokenizer"), snap.source("ingest.chunk.tokenizer")) == (
        "tok-a",
        "corpus",
    )
    assert (
        snap.get("models.assign.embed.provider"),
        snap.source("models.assign.embed.provider"),
    ) == (
        "local",
        "corpus",
    )
    assert snap.get("models.assign.embed.model") == "m-1"


def test_facts_of_unregistered_keys_are_skipped__CFG_037() -> None:
    # The default registry does not know `models.assign.embed.*` before P3, so its fact is
    # skipped, not an error.
    layer = corpus_layer(
        [],
        corpus_id="alpha",
        meta=META,
        facts={"embed_assignment": '{"provider": "p"}'},
    )
    assert dict(layer.values) == {} and layer.ignored == ()
    # `ingest.chunk.tokenizer` is registered since P2 (`keys_ingest`), so its fact is read.
    layer = corpus_layer([], corpus_id="alpha", meta=META, facts={"sizing_tokenizer": "tok-a"})
    assert dict(layer.values) == {"ingest.chunk.tokenizer": "tok-a"} and layer.ignored == ()


# --- CFG-038 ---------------------------------------------------------------------------------


def test_settings_write_raises_epoch_for_affecting_keys__CFG_038(env) -> None:  # type: ignore[no-untyped-def]
    store, _record, _ = env
    for spec in T6_SPECS:
        key = spec.key.replace("<switch>", '"index.dense"')
        assert affects_queries(key, registry=REG) is spec.aq

    start = store.epoch().epoch
    # A failure after `set` and before commit leaves neither the row nor the epoch.
    with pytest.raises(Boom), store.write(name="settings") as txn:
        CorpusSettings(store, registry=REG).set(txn, "t6.query", "2")
        raise Boom
    assert _rows(store) == [] and store.epoch().epoch == start

    _set(store, "t6.query", "2")  # no lease: a plain write
    state = store.epoch()
    assert (state.epoch, state.last_reason) == (start + 1, "settings:t6.query")

    _set(store, "t6.plain", "4")
    assert store.epoch().epoch == start + 1

    with store.write(name="settings") as txn:
        assert CorpusSettings(store, registry=REG).unset(txn, "t6.query") is True
    assert (store.epoch().epoch, store.epoch().last_reason) == (start + 2, "settings:t6.query")

    with store.write(name="settings") as txn:  # two flagged keys, one raise, first key's reason
        settings = CorpusSettings(store, registry=REG)
        settings.set(txn, "t6.plain", "5")
        settings.set(txn, LEXICAL, "false")
        settings.set(txn, "t6.query", "7")
    state = store.epoch()
    assert (state.epoch, state.last_reason) == (start + 3, f"settings:{LEXICAL}")

    # The default registry's history keys: a flagged one raises the epoch, an unflagged one
    # (`corpus_settings` is outside the visible set) commits with no raise.
    defaults = CorpusSettings(store)
    with store.write(name="settings") as txn:
        defaults.set(txn, "ingest.history.searchable", "true")
    state = store.epoch()
    assert (state.epoch, state.last_reason) == (start + 4, "settings:ingest.history.searchable")
    with store.write(name="settings") as txn:
        defaults.set(txn, "ingest.history.retention_days", "30")
    assert store.epoch().epoch == start + 4
    with store.read() as txn:
        assert ("ingest.history.retention_days", "30") in defaults.rows(txn)


def test_refused_writes_name_their_codes__CFG_038() -> None:
    with pytest.raises(RagError) as err:
        check_corpus_write("t6.nope", "1", registry=REG)
    assert err.value.code == "CFG_KEY_UNKNOWN"
    with pytest.raises(RagError) as err:
        check_corpus_write("t6.query", "not json", registry=REG)
    assert err.value.code == "CFG_VALUE_INVALID"
    with pytest.raises(RagError) as err:
        check_corpus_write("t6.query", '"text"', registry=REG)
    assert err.value.code == "CFG_VALUE_INVALID"
    with pytest.raises(RagError) as err:
        check_corpus_write("t6.query", "null", registry=REG)
    assert err.value.code == "CFG_VALUE_INVALID"
    with pytest.raises(RagError) as err:
        check_corpus_write("t6.user_only", "1", registry=REG)
    assert err.value.code == "CFG_KEY_NOT_WRITABLE"
    assert check_corpus_write("t6.weights", '{"a": 2.0}', registry=REG) == (
        "t6.weights",
        '{"a":2}',
    )


@pytest.mark.parametrize("value_json", ["not json", '"text"', "1"])
def test_layer_checked_before_the_value__CFG_251(value_json: str) -> None:
    """CFG-251: the shared check makes the layer part of step 4 (the barred prefix, then the
    allowed layers) before step 5 (the value). A key whose layers lack `corpus` is
    `CFG_KEY_NOT_WRITABLE`, reason `layer`, whatever its value, also text that is not JSON."""
    for key in ("t6.user_only", "budgets.t6.cap"):
        with pytest.raises(RagError) as err:
            check_corpus_write(key, value_json, registry=REG)
        assert err.value.code == "CFG_KEY_NOT_WRITABLE", (key, value_json)
        assert err.value.detail["reason"] == "layer"
        assert err.value.detail["layer"] == "corpus"


# --- CFG-352 ---------------------------------------------------------------------------------


def test_bad_corpus_rows_ignored_with_corpus_named__CFG_352(
    env, caplog: pytest.LogCaptureFixture
) -> None:  # type: ignore[no-untyped-def]
    store, _record, _ = env
    _plant(store, "t6.nope", f'"{SECRET_VALUE}"')  # unknown key
    _plant(store, "t6.query", f'"{SECRET_VALUE}"')  # wrong type
    _plant(store, "t6.user_only", "4")  # outside its layers
    _plant(store, "t6.restrictive", f'"{SECRET_VALUE}"')  # invalid restrictive key
    settings = CorpusSettings(store, registry=REG)
    with store.read() as txn:
        rows = settings.rows(txn)
    rows.append(("t6.plain", f"not json {SECRET_VALUE}"))  # text that is not JSON
    with caplog.at_level(logging.WARNING):
        layer = corpus_layer(rows, corpus_id="alpha", meta=store.meta(), registry=REG)

    assert set(layer.ignored) == {
        IgnoredKey("t6.nope", "corpus", "unknown"),
        IgnoredKey("t6.query", "corpus", "invalid_value"),
        IgnoredKey("t6.user_only", "corpus", "wrong_layer"),
        IgnoredKey("t6.restrictive", "corpus", "invalid_value"),
        IgnoredKey("t6.plain", "corpus", "invalid_value"),
    }
    assert "t6.nope" in layer.unknown  # retained (CFG-111)
    assert dict(layer.values) == {}

    notices = corpus_notices(layer, corpus_id="alpha")
    assert len(notices) == 5
    for n in notices:
        assert n.code == "CFG_KEY_IGNORED"
        assert n.corpus == "alpha"
        assert SECRET_VALUE not in n.message and "corpus" in n.message
    assert {n.message.split()[2] for n in notices} == {i.key for i in layer.ignored}

    warnings = [r.getMessage() for r in caplog.records if r.levelno == logging.WARNING]
    for item in layer.ignored:
        line = next(m for m in warnings if f"key={item.key} " in m)
        assert "layer=corpus" in line and f"reason={item.reason}" in line
        assert "corpus=alpha" in line
    assert not any(SECRET_VALUE in m for m in warnings)

    snap = user_snapshot("[t6]\nquery = 5\nplain = 6\nrestrictive = false\n").with_corpus(layer)
    assert (snap.get("t6.query"), snap.source("t6.query")) == (5, "user")
    assert snap.get("t6.plain") == 6
    # The invalid restrictive row holds the key at its held value although the user layer
    # holds a valid looser one (CFG-116).
    assert snap.held("t6.restrictive") is True
    assert snap.get("t6.restrictive") is True
    assert user_snapshot("[t6]\nrestrictive = false\n").held("t6.restrictive") is False

    # The unknown row survives a write of another key (CFG-111).
    _set(store, "t6.plain", "1")
    assert ("t6.nope", f'"{SECRET_VALUE}"') in _rows(store)


def test_user_held_key_with_valid_corpus_value__CFG_352__CFG_118() -> None:
    # Held by the user layer (invalid, no kept snapshot): the held value true. A valid corpus
    # value false: the stricter of the two, true.
    broken = user_snapshot('[t6]\nrestrictive = "x"\n')
    assert broken.held("t6.restrictive") and broken.get("t6.restrictive") is True
    layered = broken.with_corpus(layer_of([("t6.restrictive", "false")]))
    assert layered.get("t6.restrictive") is True
    # With a kept value of false (CFG-118) and a corpus value of false, false applies.
    kept = user_snapshot("[t6]\nrestrictive = false\n")
    broken_kept = ConfigSnapshot(REG, parse_user_bytes(b'[t6]\nrestrictive = "x"\n', REG), kept)
    assert broken_kept.get("t6.restrictive") is False
    layered = broken_kept.with_corpus(layer_of([("t6.restrictive", "false")]))
    assert layered.get("t6.restrictive") is False
    layered = broken_kept.with_corpus(layer_of([("t6.restrictive", "true")]))
    assert layered.get("t6.restrictive") is True
    # A valid corpus value over a valid user value is applied as is.
    plain = user_snapshot("[t6]\nrestrictive = true\n")
    assert plain.with_corpus(layer_of([("t6.restrictive", "false")])).get("t6.restrictive") is False


def test_corpus_layer_read_failure_fails_that_corpus_only__CFG_352(data_home: Path) -> None:
    reg, cfg = make_registry(data_home)
    store_a = SqliteCorpusStore.open(make_corpus(reg, "alpha"), "write", cfg)
    store_b = SqliteCorpusStore.open(make_corpus(reg, "beta"), "write", cfg)
    try:
        _set(store_b, "t6.query", "9")

        def broken(sql: str, params: object = ()) -> list[tuple]:
            raise sqlite3.DatabaseError("database disk image is malformed")

        for method in ("rows", "facts"):
            with pytest.raises(RagError) as err, store_a.read() as txn:
                txn.query = broken  # type: ignore[method-assign]
                getattr(CorpusSettings(store_a, registry=REG), method)(txn)
                pytest.fail(f"{method} returned instead of raising")
            assert err.value.code == "STO_DB_CORRUPT"
        layer_b = _layer_from_store(store_b, "beta")
        assert user_snapshot().with_corpus(layer_b).get("t6.query") == 9
    finally:
        store_a.close()
        store_b.close()


def test_cross_key_rule_on_corpus_over_user__CFG_352(caplog: pytest.LogCaptureFixture) -> None:
    snap = user_snapshot("[t6.pair]\nlow = 3\nhigh = 4\n")
    with caplog.at_level(logging.WARNING):
        layered = snap.with_corpus(layer_of([("t6.pair.low", "5"), ("t6.query", "8")]))
    assert IgnoredKey("t6.pair.low", "corpus", "invalid_value") in layered.corpus_layer.ignored
    assert (layered.get("t6.pair.low"), layered.source("t6.pair.low")) == (3, "user")
    assert layered.get("t6.pair.high") == 4
    assert layered.get("t6.query") == 8  # other keys of the layer still apply
    assert any(
        "key=t6.pair.low " in r.getMessage() and "corpus=alpha" in r.getMessage()
        for r in caplog.records
    )
    notices = corpus_notices(layered.corpus_layer, corpus_id="alpha")
    assert [n.corpus for n in notices] == ["alpha"]
    # A corpus pair that keeps the rule applies.
    ok = snap.with_corpus(layer_of([("t6.pair.low", "4")]))
    assert ok.get("t6.pair.low") == 4


# --- CFG-103, CFG-120: the write-time cross-key check on effective values (R3-F2) ----------


def test_corpus_write_checked_on_effective_values__CFG_103__CFG_120(env) -> None:  # type: ignore[no-untyped-def]
    """A writer with a snapshot checks a corpus write against the effective values the write
    would produce, and `set` re-checks against the same view, never only the defaults."""
    store, _, _ = env
    settings = CorpusSettings(store, registry=REG)
    # (a) The user layer raises `high` to 100: `low = 50` is valid in the effective
    # configuration (though not against the default `high = 10`), and is accepted.
    wide = user_snapshot("[t6.pair]\nhigh = 100\n")
    effective = wide.with_corpus(_layer_from_store(store, "alpha"))
    assert check_corpus_write("t6.pair.low", "50", registry=REG, effective=effective) == (
        "t6.pair.low",
        "50",
    )
    with store.write(name="settings") as txn:
        settings.set(txn, "t6.pair.low", "50", effective=effective)
    assert ("t6.pair.low", "50") in _rows(store)
    assert wide.with_corpus(_layer_from_store(store, "alpha")).get("t6.pair.low") == 50
    # (b) The user layer lowers `high` to 3: `low = 5` breaks the rule on the effective values
    # (though it holds against the default `high = 10`) and is refused; nothing is stored.
    narrow = user_snapshot("[t6.pair]\nhigh = 3\n")
    effective = narrow.with_corpus(_layer_from_store(store, "alpha"))
    with pytest.raises(RagError) as err:
        check_corpus_write("t6.pair.low", "5", registry=REG, effective=effective)
    assert err.value.code == "CFG_VALUE_INVALID"
    before = _rows(store)
    with pytest.raises(RagError) as err, store.write(name="settings") as txn:
        settings.set(txn, "t6.pair.low", "5", effective=effective)
    assert err.value.code == "CFG_VALUE_INVALID"
    assert _rows(store) == before
    # (c) The corpus layer's own rows count: with a stored `high = 100` and no user value,
    # `low = 60` is valid; lowering `high` below the stored `low = 60` is refused.
    _set(store, "t6.pair.high", "100")
    plain = user_snapshot()
    effective = plain.with_corpus(_layer_from_store(store, "alpha"))
    with store.write(name="settings") as txn:
        settings.set(txn, "t6.pair.low", "60", effective=effective)
    effective = plain.with_corpus(_layer_from_store(store, "alpha"))
    before = _rows(store)
    with pytest.raises(RagError) as err, store.write(name="settings") as txn:
        settings.set(txn, "t6.pair.high", "20", effective=effective)
    assert err.value.code == "CFG_VALUE_INVALID"
    assert _rows(store) == before
    # Without a view the registry defaults stand in, as before.
    with pytest.raises(RagError) as err:
        check_corpus_write("t6.pair.low", "50", registry=REG)
    assert err.value.code == "CFG_VALUE_INVALID"


# --- CFG-103, CFG-120: `unset` is checked like `set` (FB2-F1) ---------------------------------


def _unset(store, key, **kw):  # type: ignore[no-untyped-def]
    with store.write(name="settings") as txn:
        return CorpusSettings(store, registry=REG).unset(txn, key, **kw)


def _effective(store, snap):  # type: ignore[no-untyped-def]
    return snap.with_corpus(_layer_from_store(store, "alpha"))


def test_unset_that_would_break_a_pair_is_refused__CFG_103__CFG_120(env) -> None:  # type: ignore[no-untyped-def]
    """FB2-F1: with stored `high = 100` and `low = 60`, removing `high` drops it to the default
    10, which every load would then ignore `low` for. The unset is refused and writes nothing."""
    store, _, _ = env
    _set(store, "t6.pair.high", "100")
    plain = user_snapshot()
    effective = _effective(store, plain)
    with store.write(name="settings") as txn:
        CorpusSettings(store, registry=REG).set(txn, "t6.pair.low", "60", effective=effective)
    before, epoch = _rows(store), store.epoch().epoch
    with pytest.raises(RagError) as err:
        _unset(store, "t6.pair.high", effective=_effective(store, plain))
    assert err.value.code == "CFG_VALUE_INVALID"
    assert _rows(store) == before and store.epoch().epoch == epoch
    # Removing `low` can only help the pair, and is allowed.
    assert _unset(store, "t6.pair.low", effective=_effective(store, plain)) is True
    assert _unset(store, "t6.pair.high", effective=_effective(store, plain)) is True


def test_unset_falls_back_to_the_user_layer_value__CFG_103__CFG_013(env) -> None:  # type: ignore[no-untyped-def]
    """The layer below is the user layer, not the default: with a user `high = 100`, removing the
    corpus `high = 200` keeps `low = 50` valid; with a user `high = 3` it breaks it."""
    store, _, _ = env
    _plant(store, "t6.pair.high", "200")
    _plant(store, "t6.pair.low", "50")
    roomy = user_snapshot("[t6.pair]\nhigh = 100\n")
    narrow = user_snapshot("[t6.pair]\nhigh = 3\n")
    with pytest.raises(RagError) as err:
        _unset(store, "t6.pair.high", effective=_effective(store, narrow))
    assert err.value.code == "CFG_VALUE_INVALID"
    assert ("t6.pair.high", "200") in _rows(store)
    assert _unset(store, "t6.pair.high", effective=_effective(store, roomy)) is True
    assert _rows(store) == [("t6.pair.low", "50")]
    assert roomy.with_corpus(_layer_from_store(store, "alpha")).get("t6.pair.low") == 50


def test_unset_of_an_unchanged_effective_value_is_allowed__CFG_103__CFG_013(env) -> None:  # type: ignore[no-untyped-def]
    """A row the load already ignores changes no effective value when removed, so a broken pair
    can still be cleaned up; so can a row that equals the layer below."""
    store, _, _ = env
    _plant(store, "t6.pair.high", "5")
    _plant(store, "t6.pair.low", "60")  # ignored on load: 60 > 5 (both dropped)
    snap = user_snapshot()
    assert _unset(store, "t6.pair.low", effective=_effective(store, snap)) is True
    assert _unset(store, "t6.pair.high", effective=_effective(store, snap)) is True
    assert _rows(store) == []


# --- CFG-103, CFG-120: `set` and `unset` read the corpus layer from the stored rows (FB-8) ---


class _ThinView:
    """An `EffectiveView` that is not a `ConfigSnapshot` (FB7-R3-1 (c))."""

    def __init__(self, snap: ConfigSnapshot) -> None:
        self._snap = snap

    def get(self, key: str) -> object:
        return self._snap.get(key)


def _set_kw(store, key, value_json, **kw):  # type: ignore[no-untyped-def]
    with store.write(name="settings") as txn:
        CorpusSettings(store, registry=REG).set(txn, key, value_json, **kw)


@pytest.mark.parametrize(
    "view",
    ["none", "user_snapshot", "stale_corpus_layer"],
)
def test_set_and_unset_check_the_stored_rows_whatever_view_is_passed__CFG_103__CFG_120(
    env,  # type: ignore[no-untyped-def]
    view: str,
) -> None:
    """FB7-R3-1 (a), (b) and a stale view: the stored rows `high = 100`, `low = 60` are a valid
    pair. Removing `high` (default 10) or lowering it to 20 would make every load ignore `low`.
    Both are refused whether the caller passes no view, a snapshot without the corpus layer,
    or a snapshot whose corpus layer was read before `low` was stored: `set` and `unset` read
    the corpus layer from the rows in their own transaction. Nothing is written."""
    store, _, _ = env
    _plant(store, "t6.pair.high", "100")
    stale = _effective(store, user_snapshot())  # holds `high = 100` and no `low`
    _plant(store, "t6.pair.low", "60")
    kw = {
        "none": {},
        "user_snapshot": {"effective": user_snapshot()},
        "stale_corpus_layer": {"effective": stale},
    }[view]
    before, epoch = _rows(store), store.epoch().epoch
    with pytest.raises(RagError) as err:
        _unset(store, "t6.pair.high", **kw)
    assert err.value.code == "CFG_VALUE_INVALID"
    with pytest.raises(RagError) as err:
        _set_kw(store, "t6.pair.high", "20", **kw)
    assert err.value.code == "CFG_VALUE_INVALID"
    assert _rows(store) == before and store.epoch().epoch == epoch
    # The writes the stored pair allows still pass with the same view.
    _set_kw(store, "t6.pair.high", "80", **kw)
    assert _unset(store, "t6.pair.low", **kw) is True
    assert _unset(store, "t6.pair.high", **kw) is True
    assert _rows(store) == []


def test_unset_takes_the_layer_below_from_the_snapshot_without_its_corpus_layer__CFG_103__CFG_013(
    env,  # type: ignore[no-untyped-def]
) -> None:
    """FB7-R3-1 (c): a user layer `high = 3` under corpus rows `high = 200`, `low = 5`.
    Removing `high` would leave `high = 3` and `low = 5` ignored, so it is refused when the
    user snapshot is passed (with or without its corpus layer); with a user `high = 100` it is
    allowed. A view that is not a `ConfigSnapshot` cannot say what the layer below is, and is
    refused for `set` and `unset` alike (`TypeError`)."""
    store, _, _ = env
    _plant(store, "t6.pair.high", "200")
    _plant(store, "t6.pair.low", "5")
    narrow = user_snapshot("[t6.pair]\nhigh = 3\n")
    for given in (narrow, _effective(store, narrow)):
        with pytest.raises(RagError) as err:
            _unset(store, "t6.pair.high", effective=given)
        assert err.value.code == "CFG_VALUE_INVALID"
    with pytest.raises(TypeError):
        _unset(store, "t6.pair.high", effective=_ThinView(_effective(store, narrow)))
    with pytest.raises(TypeError):
        _set_kw(store, "t6.pair.low", "4", effective=_ThinView(narrow))
    assert sorted(_rows(store)) == [("t6.pair.high", "200"), ("t6.pair.low", "5")]
    roomy = user_snapshot("[t6.pair]\nhigh = 100\n")
    assert _unset(store, "t6.pair.high", effective=roomy) is True
    assert _rows(store) == [("t6.pair.low", "5")]


def test_unset_allowed_while_rows_the_load_already_ignores_stay_ignored__CFG_103__CFG_013(
    env,  # type: ignore[no-untyped-def]
) -> None:
    """FB7-R3-3: the check refuses only a removal that makes the load ignore a row it applies
    now. A broken pair (`high = 5`, `low = 60`, both ignored) does not block removing an
    unrelated row, nor either row of the pair; with a user `high = 100`, removing the corpus
    `high` lets `low = 60` apply (FB7-R3-4: no rule is broken). Setting an unrelated key is
    not blocked by the broken pair either."""
    store, _, _ = env
    _plant(store, "t6.pair.high", "5")
    _plant(store, "t6.pair.low", "60")
    _plant(store, "t6.query", "8")
    assert _unset(store, "t6.query") is True
    _set_kw(store, "t6.plain", "4")
    assert _unset(store, "t6.plain") is True
    roomy = user_snapshot("[t6.pair]\nhigh = 100\n")
    assert _effective(store, roomy).get("t6.pair.low") == 1  # the pair is ignored now
    assert _unset(store, "t6.pair.high", effective=roomy) is True
    assert _effective(store, roomy).get("t6.pair.low") == 60
    assert _unset(store, "t6.pair.low", effective=roomy) is True
    assert _rows(store) == []


def test_set_refused_when_a_stored_ignored_row_would_make_it_ignored__CFG_103__CFG_120(
    env,  # type: ignore[no-untyped-def]
) -> None:
    """FB13b-F1: with a broken pair stored (`high = 5`, `low = 30`, both ignored, so the
    effective values are the defaults), `set low = 8` passes the check against the defaults,
    but the next load would ignore it with `high = 5`. The write is refused and writes nothing;
    a write that repairs the pair, or one to an unrelated key, is allowed."""
    store, _, _ = env
    _plant(store, "t6.pair.high", "5")
    _plant(store, "t6.pair.low", "30")
    before, epoch = _rows(store), store.epoch().epoch
    for key, value in (("t6.pair.low", "8"), ("t6.pair.high", "6")):
        with pytest.raises(RagError) as err:
            _set_kw(store, key, value)
        assert err.value.code == "CFG_VALUE_INVALID"
        assert _rows(store) == before and store.epoch().epoch == epoch
    _set_kw(store, "t6.plain", "4")
    _set_kw(store, "t6.pair.low", "3")
    plain = user_snapshot()
    effective = _effective(store, plain)
    assert (effective.get("t6.pair.low"), effective.get("t6.pair.high")) == (3, 5)


def test_corpus_write_refused_when_a_dropped_row_breaks_another_rule__ING_204__CFG_103(
    env,  # type: ignore[no-untyped-def]
) -> None:
    """U14-R1 on the corpus write path (CFG-251 step 5): with a stored `target_tokens` of 600
    (ignored by the size rule, so the target is the default 350), an overlap of 55 passes the
    overlap rule against 600 but breaks it against 350, so the next load would ignore it. The
    write is refused and writes nothing; an overlap within 10 % of 350 is written."""
    store, _, _ = env
    target, overlap = "ingest.chunk.target_tokens", "ingest.chunk.overlap_tokens"
    _plant(store, target, "600")
    before, epoch = _rows(store), store.epoch().epoch
    with pytest.raises(RagError) as err:
        _set_kw(store, overlap, "55")
    assert err.value.code == "CFG_VALUE_INVALID"
    assert _rows(store) == before and store.epoch().epoch == epoch
    _set_kw(store, overlap, "35")
    effective = _effective(store, user_snapshot())
    assert (effective.get(overlap), effective.get(target)) == (35, 350)


def _chain_a(value: object, view: EffectiveView) -> str | None:
    # While `t14.c` is below 10, `t14.a` is at most `t14.b`.
    c, b = view.get("t14.c"), view.get("t14.b")
    if isinstance(c, int) and c < 10 and isinstance(b, int) and isinstance(value, int):
        return None if value <= b else "t14.a at most t14.b while t14.c is below 10"
    return None


def _chain_b(value: object, view: EffectiveView) -> str | None:
    c = view.get("t14.c")
    if isinstance(c, int) and isinstance(value, int) and value > c:
        return "t14.b at most t14.c"
    return None


REG_CHAIN = KeyRegistry(
    [
        *default_registry().keys(),
        _spec("t14.a", "int", 1, validator=_chain_a),
        _spec("t14.b", "int", 1, validator=_chain_b),
        _spec("t14.c", "int", 100),
    ]
)


def test_a_validator_drop_rechecks_the_validators_checked_before_it__CFG_103() -> None:
    """U14-R1 for owners' validators: a layer with `a = 20`, `b = 50`, `c = 5`. Checked in that
    order on the layer's values, `a` holds against `b = 50`, then `b` breaks against `c = 5` and
    is ignored, so `b` is the default 1 and `a = 20` breaks its rule: it is ignored in a further
    pass. Each key is ignored once, in the user layer and in the corpus layer."""
    raw = b"[t14]\na = 20\nb = 50\nc = 5\n"
    loaded = parse_user_bytes(raw, REG_CHAIN)
    assert loaded.values == {"t14.c": 5}
    assert sorted((i.key, i.reason) for i in loaded.ignored) == [
        ("t14.a", "invalid_value"),
        ("t14.b", "invalid_value"),
    ]
    base = ConfigSnapshot(REG_CHAIN, parse_user_bytes(b"", REG_CHAIN))
    rows = [("t14.a", "20"), ("t14.b", "50"), ("t14.c", "5")]
    layered = base.with_corpus(corpus_layer(rows, corpus_id="alpha", meta=META, registry=REG_CHAIN))
    assert [layered.get(k) for k in ("t14.a", "t14.b", "t14.c")] == [1, 1, 5]
    assert sorted((i.key, i.layer) for i in layered.corpus_layer.ignored) == [  # type: ignore[union-attr]
        ("t14.a", "corpus"),
        ("t14.b", "corpus"),
    ]


# --- U14-S2: one view per pass, so the order of rules and keys changes nothing ---------------


def _sum_check(other: str):  # type: ignore[no-untyped-def]
    def check(value: object, view: EffectiveView) -> str | None:
        seen = view.get(other)
        if isinstance(seen, int) and isinstance(value, int) and value + seen > 10:
            return "t15.x plus t15.y at most 10"
        return None

    return check


REG_PAIR_CHECKS = KeyRegistry(
    [
        *default_registry().keys(),
        _spec("t15.x", "int", 0, validator=_sum_check("t15.y")),
        _spec("t15.y", "int", 0, validator=_sum_check("t15.x")),
    ]
)


def test_validators_of_one_pass_read_one_view__CFG_103() -> None:
    """U14-S2 for owners' validators: `x = 6` and `y = 6` each pass their check against the
    other's default 0, and each breaks it against the other's 6, the values the load read. Both
    are checked on that one view, so both are ignored, whichever key comes first in the layer.
    On a view that changed as keys were dropped, the first key checked would be ignored and the
    second kept, against the first's default."""
    results = []
    for raw in (b"[t15]\nx = 6\ny = 6\n", b"[t15]\ny = 6\nx = 6\n"):
        loaded = parse_user_bytes(raw, REG_PAIR_CHECKS)
        results.append((dict(loaded.values), loaded.ignored))
    assert results[0] == results[1]
    assert results[0] == (
        {},
        (
            IgnoredKey("t15.x", "user", "invalid_value"),
            IgnoredKey("t15.y", "user", "invalid_value"),
        ),
    )
    base = ConfigSnapshot(REG_PAIR_CHECKS, parse_user_bytes(b"", REG_PAIR_CHECKS))
    results = []
    for rows in ([("t15.x", "6"), ("t15.y", "6")], [("t15.y", "6"), ("t15.x", "6")]):
        layer = corpus_layer(rows, corpus_id="alpha", meta=META, registry=REG_PAIR_CHECKS)
        layered = base.with_corpus(layer)
        results.append(
            ([layered.get(k) for k in ("t15.x", "t15.y")], layered.corpus_layer.ignored)  # type: ignore[union-attr]
        )
    assert results[0] == results[1]
    assert results[0] == (
        [0, 0],
        (
            IgnoredKey("t15.x", "corpus", "invalid_value"),
            IgnoredKey("t15.y", "corpus", "invalid_value"),
        ),
    )
    # A pair that keeps the check is kept whole.
    assert parse_user_bytes(b"[t15]\nx = 4\ny = 6\n", REG_PAIR_CHECKS).values == {
        "t15.x": 4,
        "t15.y": 6,
    }


@pytest.mark.parametrize("reverse", [False, True])
def test_corpus_write_refused_whatever_the_rules_order__ING_204__CFG_103(
    env,  # type: ignore[no-untyped-def]
    monkeypatch: pytest.MonkeyPatch,
    reverse: bool,
) -> None:
    """U14-S2 on the corpus write path (CFG-251 step 5): with stored rows `target_tokens = 600`
    and `overlap_tokens = 100`, the layer breaks both rules (600 is above the maximum of 512;
    100 is above 10 % of 600), so every load ignores the layer's three chunk keys. A write of
    `min_tokens = 20` would be ignored by the next load, so it is refused and writes nothing,
    whichever rule is registered first. When the overlap rule was checked first on a view its
    own drop had changed, the size rule held on the default target and the write was kept."""
    store, _, _ = env
    target, overlap, minimum = (
        "ingest.chunk.target_tokens",
        "ingest.chunk.overlap_tokens",
        "ingest.chunk.min_tokens",
    )
    if reverse:
        forward = KeyRegistry.rules
        monkeypatch.setattr(KeyRegistry, "rules", lambda self: list(reversed(forward(self))))
    _plant(store, target, "600")
    _plant(store, overlap, "100")
    before, epoch = _rows(store), store.epoch().epoch
    with pytest.raises(RagError) as err:
        _set_kw(store, minimum, "20")
    assert err.value.code == "CFG_VALUE_INVALID"
    assert _rows(store) == before and store.epoch().epoch == epoch
    layered = _effective(store, user_snapshot())
    assert {i.key for i in layered.corpus_layer.ignored} == {target, overlap}  # type: ignore[union-attr]


# --- CFG-116, CFG-118, D-105: a held key of a type with no order (R3-F3) --------------------

_POLICY = _spec(
    "t6r.policy",
    "enum",
    "ask",
    enum=("always", "ask", "never"),
    restrictive=True,
    held_value="never",
    klass="S",
)
REG_POLICY = KeyRegistry([*default_registry().keys(), _POLICY])


def _policy_snapshot(toml: str, kept: ConfigSnapshot | None = None) -> ConfigSnapshot:
    return ConfigSnapshot(REG_POLICY, parse_user_bytes(toml.encode("utf-8"), REG_POLICY), kept)


def _policy_layer(value: str) -> LoadedLayer:
    return corpus_layer(
        [("t6r.policy", f'"{value}"')], corpus_id="alpha", meta=META, registry=REG_POLICY
    )


def test_held_unordered_key_never_loosens_to_kept_value__CFG_116__CFG_118__D_105() -> None:
    good = _policy_snapshot('[t6r]\npolicy = "always"\n')
    assert good.with_corpus(_policy_layer("never")).get("t6r.policy") == "never"
    # The user file stops parsing, or gets an invalid value: the key is held with the kept
    # value "always". The corpus's "never" must not loosen to it.
    for broken in (
        _policy_snapshot("[t6r\n", good),
        _policy_snapshot('[t6r]\npolicy = "sometimes"\n', good),
    ):
        assert broken.held("t6r.policy") and broken.get("t6r.policy") == "always"
        layered = broken.with_corpus(_policy_layer("never"))
        assert layered.get("t6r.policy") == "never"
        # Unequal values with no order: the held value, the key's strictest (fail closed).
        layered = broken.with_corpus(_policy_layer("ask"))
        assert (layered.get("t6r.policy"), layered.source("t6r.policy")) == ("never", "default")
        # Equal values apply.
        layered = broken.with_corpus(_policy_layer("always"))
        assert layered.get("t6r.policy") == "always"
    # A process that starts with a broken file has the held value.
    start = _policy_snapshot("[t6r\n")
    assert start.with_corpus(_policy_layer("always")).get("t6r.policy") == "never"


# --- STO-053 (M1 part), STO-283, RR-7 --------------------------------------------------------


def _plant_rebuild(store: SqliteCorpusStore) -> None:
    with store.write(name="plant") as txn:
        txn.execute(
            "INSERT OR REPLACE INTO corpus_meta (key, value) VALUES ('keyword_rebuild', '{}')"
        )
        txn.execute("CREATE VIRTUAL TABLE IF NOT EXISTS chunk_fts_new USING fts5(body)")
        txn.execute("CREATE VIRTUAL TABLE IF NOT EXISTS chunk_trgm_new USING fts5(body)")


def _rebuild_state(store: SqliteCorpusStore) -> tuple[bool, set[str]]:
    with store.read() as txn:
        row = txn.query("SELECT 1 FROM corpus_meta WHERE key = 'keyword_rebuild'")
        names = {
            r[0]
            for r in txn.query(
                "SELECT name FROM sqlite_master WHERE name IN ('chunk_fts_new', 'chunk_trgm_new')"
            )
        }
    return bool(row), names


BOTH = {"chunk_fts_new", "chunk_trgm_new"}


def test_lexical_switch_write_discards_keyword_rebuild__STO_053(env) -> None:  # type: ignore[no-untyped-def]
    store, _record, _ = env
    previous = corpus_module._lease_verifier

    def refuse(_lease: object) -> bool:
        raise AssertionError("a settings write consults no lease")

    corpus_module.set_lease_verifier(refuse)  # this store holds no lease
    try:
        _plant_rebuild(store)
        # A failure after `set` and before commit leaves all three.
        with pytest.raises(Boom), store.write(name="settings") as txn:
            CorpusSettings(store, registry=REG).set(txn, LEXICAL, "false")
            raise Boom
        assert _rebuild_state(store) == (True, BOTH)

        _set(store, LEXICAL, "false")  # a new value: no row before
        assert _rebuild_state(store) == (False, set())

        _plant_rebuild(store)
        _set(store, LEXICAL, "false")  # the same value
        assert _rebuild_state(store) == (True, BOTH)
        _set(store, "t6.query", "3")  # another key
        assert _rebuild_state(store) == (True, BOTH)

        _set(store, LEXICAL, "true")  # a changed value
        assert _rebuild_state(store) == (False, set())

        _plant_rebuild(store)
        with store.write(name="settings") as txn:
            assert CorpusSettings(store, registry=REG).unset(txn, LEXICAL) is True
        assert _rebuild_state(store) == (False, set())

        _plant_rebuild(store)
        with store.write(name="settings") as txn:  # no row to remove: nothing discarded
            assert CorpusSettings(store, registry=REG).unset(txn, LEXICAL) is False
        assert _rebuild_state(store) == (True, BOTH)
    finally:
        corpus_module.set_lease_verifier(previous)
