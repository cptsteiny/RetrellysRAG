"""`corpus_settings` rows and the `corpus_meta` facts of the corpus layer (spec 12 CFG-035 to
CFG-038; spec 07 COR-061, COR-062; spec 02 STO-053).

`CorpusSettings` never opens or commits a transaction: the caller passes the transaction of a
`store.read()` (the query's own, CFG-006) or a `store.write(...)`. A write is one that any
server process may make, with no lease and no fence (STO-053, COR-062). `corpus_settings` is
outside the visible-table set, so only a key flagged as affecting queries raises the epoch, in
the same transaction, with reason `settings:<key>` (CFG-038, STO-151; a second raise in one
transaction keeps the first reason).

A write that changes the stored value of `tiers.switches."index.lexical"`, or removes its row,
also discards a keyword rebuild in the same transaction (STO-053, STO-283): the `keyword_rebuild`
progress row is deleted and `chunk_fts_new` and `chunk_trgm_new` are dropped. These statements
write no visible table and raise no epoch of their own; the rebuild job, finding its row gone,
starts over.

A read failure is not caught: it fails that corpus's operation with the code the store gives it
(CFG-352).
"""

from __future__ import annotations

import json

from retrellysrag.config.corpus_layer import (
    FIXED_KEYS,
    META_KEYS,
    affects_queries,
    check_corpus_write,
    corpus_layer,
)
from retrellysrag.config.keys import canonical_key, parse_key
from retrellysrag.config.registry import KeyRegistry, default_registry
from retrellysrag.config.resolver import ConfigSnapshot
from retrellysrag.config.userfile import EMPTY
from retrellysrag.model.errors import make_error
from retrellysrag.model.timefmt import utc_now
from retrellysrag.storage.corpus import ReadTxn, WriteTxn
from retrellysrag.storage.protocols import CorpusStore

__all__ = ["LEXICAL_SWITCH_KEY", "CorpusSettings"]

LEXICAL_SWITCH_KEY = canonical_key(("tiers", "switches", "index.lexical"))
_FACT_ROWS = ("sizing_tokenizer", "embed_assignment")  # CFG-037
_DISCARD_REBUILD = (  # STO-283, RR-7: inline, so this module does not import the keyword index
    "DELETE FROM corpus_meta WHERE key = 'keyword_rebuild'",
    "DROP TABLE IF EXISTS chunk_fts_new",
    "DROP TABLE IF EXISTS chunk_trgm_new",
)


def _same_json(a: str | None, b: str | None) -> bool:
    """True when two stored JSON texts hold the same value of the same JSON type."""
    if a is None or b is None:
        return a is b

    def norm(text: str) -> str:
        try:
            return json.dumps(json.loads(text), sort_keys=True, separators=(",", ":"))
        except (ValueError, TypeError, RecursionError):
            return text

    return norm(a) == norm(b)


def _canonical(key: str) -> str:
    try:
        return canonical_key(parse_key(key))
    except ValueError:
        return key


class CorpusSettings:
    """The corpus layer's rows of one corpus database (CFG-035)."""

    def __init__(self, store: CorpusStore, *, registry: KeyRegistry | None = None) -> None:
        self._store = store
        self._registry = registry or default_registry()

    def rows(self, txn: ReadTxn) -> list[tuple[str, str]]:
        """Every row as `(key, value_json)`, unknown keys included (CFG-111), in key order."""
        return [
            (str(k), str(v))
            for k, v in txn.query("SELECT key, value_json FROM corpus_settings ORDER BY key")
        ]

    def facts(self, txn: ReadTxn) -> dict[str, str]:
        """The `corpus_meta` rows the layer shows read-only: `sizing_tokenizer` and
        `embed_assignment`, those present (CFG-037)."""
        marks = ", ".join("?" for _ in _FACT_ROWS)
        return {
            str(k): str(v)
            for k, v in txn.query(
                f"SELECT key, value FROM corpus_meta WHERE key IN ({marks})", _FACT_ROWS
            )
        }

    def _stored(self, txn: WriteTxn, key: str) -> str | None:
        found = txn.query("SELECT value_json FROM corpus_settings WHERE key = ?", (key,))
        return None if not found else str(found[0][0])

    def _after_change(self, txn: WriteTxn, key: str, changed: bool) -> None:
        if affects_queries(key, registry=self._registry):
            self._store.bump_epoch(txn, f"settings:{key}")
        if changed and key == LEXICAL_SWITCH_KEY:
            for sql in _DISCARD_REBUILD:
                txn.execute(sql)

    def _layered(
        self,
        txn: WriteTxn,
        effective: ConfigSnapshot | None,
        rows: list[tuple[str, str]],
    ) -> ConfigSnapshot:
        """``effective`` (the user layer and the registry defaults below it) with the corpus layer
        read from ``rows`` in place of any it holds (FB-8): a write is checked against the rows
        stored in its own transaction, never against a view its caller read earlier."""
        if effective is None:
            base = ConfigSnapshot(self._registry, EMPTY)
        elif isinstance(effective, ConfigSnapshot):
            base = effective
        else:
            raise TypeError(
                "effective must be a ConfigSnapshot (its user layer is the layer below)"
            )
        found = txn.query("SELECT value FROM corpus_meta WHERE key = 'corpus_id'")
        layer = corpus_layer(
            rows,
            corpus_id=str(found[0][0]) if found else "",
            meta=None,  # `corpus_uid` is not a registry key; no rule reads it
            facts=self.facts(txn),
            registry=self._registry,
            log=False,
        )
        return base.with_corpus(layer, log=False)

    def set(
        self,
        txn: WriteTxn,
        key: str,
        value_json: str,
        *,
        effective: ConfigSnapshot | None = None,
    ) -> None:
        """Validate (`check_corpus_write`) and write one row. Raises the codes of
        `check_corpus_write`; a refused write writes nothing and raises no epoch.

        The write is checked (CFG-103, CFG-120) against the effective configuration before it:
        the corpus layer read from the rows stored now, in ``txn``, over ``effective``'s user
        layer. ``effective`` is a `ConfigSnapshot`; a corpus layer it holds is not used. Without
        it the registry defaults stand in for the user layer. Any other view raises
        `TypeError`."""
        if not isinstance(txn, WriteTxn):
            raise TypeError("set needs the transaction of a write()")
        rows = self.rows(txn)
        view = self._layered(txn, effective, rows)
        canonical, normalized = check_corpus_write(
            key, value_json, registry=self._registry, effective=view
        )
        self._check_layer_after(
            txn,
            canonical,
            effective,
            now=view,
            rows_after=[
                *(r for r in rows if _canonical(r[0]) != canonical),
                (canonical, normalized),
            ],
            written=True,
        )
        old = self._stored(txn, canonical)
        txn.execute(
            "INSERT INTO corpus_settings (key, value_json, updated_at) VALUES (?, ?, ?)"
            " ON CONFLICT (key) DO UPDATE SET value_json = excluded.value_json,"
            " updated_at = excluded.updated_at",
            (canonical, normalized, utc_now()),
        )
        self._after_change(txn, canonical, not _same_json(old, normalized))

    def unset(
        self,
        txn: WriteTxn,
        key: str,
        *,
        effective: ConfigSnapshot | None = None,
    ) -> bool:
        """Delete the row of ``key`` (CFG-013). True when a row was removed; only then is the
        epoch raised for a flagged key. A fixed or assignment key has no row and is refused as
        a write is (`COR_KEY_FIXED`, `CFG_KEY_NOT_WRITABLE`).

        The key then takes the value of the layer below, so the removal is checked as `set`
        checks a write (CFG-103, CFG-120): the corpus layer is read from the rows stored now, in
        ``txn``, with and without this row, each over ``effective``'s user layer (a
        `ConfigSnapshot`; a corpus layer it holds is not used; without it the registry defaults
        stand in; any other view raises `TypeError`). When the layer without the row ignores a
        row that the layer with it applies, the removal would break a rule, and it is refused
        with `CFG_VALUE_INVALID`; nothing is removed. A row the load already ignores never
        blocks a removal, so a broken pair can be cleaned up."""
        if not isinstance(txn, WriteTxn):
            raise TypeError("unset needs the transaction of a write()")
        canonical = _canonical(key)
        _refuse_fact(canonical, self._registry)
        if self._stored(txn, canonical) is None:
            return False
        self._check_unset(txn, canonical, effective)
        txn.execute("DELETE FROM corpus_settings WHERE key = ?", (canonical,))
        self._after_change(txn, canonical, True)
        return True

    def _check_unset(self, txn: WriteTxn, canonical: str, effective: ConfigSnapshot | None) -> None:
        """Raise `CFG_VALUE_INVALID` when removing the row makes the load ignore another row."""
        rows = self.rows(txn)
        self._check_layer_after(
            txn,
            canonical,
            effective,
            now=self._layered(txn, effective, rows),
            rows_after=[r for r in rows if _canonical(r[0]) != canonical],
            written=False,
        )

    def _check_layer_after(
        self,
        txn: WriteTxn,
        canonical: str,
        effective: ConfigSnapshot | None,
        *,
        now: ConfigSnapshot,
        rows_after: list[tuple[str, str]],
        written: bool,
    ) -> None:
        """Raise `CFG_VALUE_INVALID` when the load of ``rows_after`` would ignore a row the
        load now applies, or, for a write (``written``), the written row itself: a row that
        the load already ignores can make a new value ignored too (review FB13b-F1)."""
        after = self._layered(txn, effective, rows_after)
        ignored_after = _ignored(after)
        newly = ignored_after - _ignored(now) - {canonical}
        if written and canonical in ignored_after:
            newly.add(canonical)
        if not newly:
            return
        spec = self._registry.lookup(canonical)
        broken = [
            rule.expected
            for rule in (spec.rules if spec is not None else ())
            if newly & set(rule.keys)
        ]
        expected = "; ".join(broken) or f"the corpus rows of {', '.join(sorted(newly))} stay valid"
        raise make_error("CFG_VALUE_INVALID", key=canonical, detail={"expected": expected})


def _ignored(snapshot: ConfigSnapshot) -> set[str]:
    layer = snapshot.corpus_layer
    return set() if layer is None else {item.key for item in layer.ignored}


def _refuse_fact(canonical: str, registry: KeyRegistry) -> None:
    """Raise the write error of a fixed or assignment key (CFG-037, CFG-122)."""
    if canonical in FIXED_KEYS or canonical in META_KEYS:
        check_corpus_write(canonical, "null", registry=registry)
