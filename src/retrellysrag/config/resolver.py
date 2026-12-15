"""Layer resolution: the effective value of a key (spec 12 section 2).

M0 has two layers, the registry defaults and the user file. ``ConfigSnapshot`` is
immutable: a caller that reads configuration takes one per query or job step (CFG-006).
Merging follows CFG-010 to CFG-014: a scalar or a list of the user layer replaces the
default whole; a table merges per leaf; a derived default is computed when no layer holds
a value. A restrictive key whose value cannot be read is held (CFG-116): it takes the
effective value it had in the last snapshot whose user layer the process read validly, as
that snapshot resolved it (a stated value merged with the default leaves of a table, a
default, or a derived default computed from that snapshot), never a value recomputed from
the broken file (CFG-118, D-070 (1)). With no such value it takes its held value (CFG-112,
D-062).

From M1 a snapshot may carry one corpus layer (``with_corpus``, CFG-003): a key whose layers
include ``corpus`` and that the corpus layer holds takes the corpus value, a table merging per
leaf over the lower effective value (CFG-012). A restrictive key whose corpus row is invalid is
held at its held value, the strictest value of the key (CFG-116, CFG-352). A key already held
by the user layer keeps its M0 resolution unless the corpus layer gives a valid value; then the
stricter of the two applies (CFG-118), which in P1 is defined for ``bool`` keys only; another
type takes its held value when the two differ (fail closed) until P3 adds a per-key order.
"""

from __future__ import annotations

import copy
import dataclasses
from typing import Literal

from retrellysrag.config.corpus_layer import is_fact_key, log_ignored
from retrellysrag.config.keys import canonical_key, parse_key
from retrellysrag.config.registry import KeyRegistry, KeySpec, Layer
from retrellysrag.config.userfile import IgnoredKey, LoadedLayer
from retrellysrag.model.errors import RagError, make_error

__all__ = ["ConfigSnapshot"]


class ConfigSnapshot:
    """The effective values of every key for one load of the layers."""

    def __init__(
        self,
        registry: KeyRegistry,
        user: LoadedLayer,
        kept: ConfigSnapshot | None = None,
    ) -> None:
        """``kept`` is the last snapshot whose user layer parsed, the one a held key reads its
        last effective value from (CFG-118, D-070 (1)); ``None`` before any such load."""
        self._registry = registry
        self._user = user
        self._corpus: LoadedLayer | None = None
        self._corpus_invalid: frozenset[str] = frozenset()
        self._invalid = frozenset(i.key for i in user.ignored if i.reason != "unknown")
        if kept is not None and not kept._user.parse_ok:
            kept = kept._kept
        self._kept: ConfigSnapshot | None = None
        self._kept_values: dict[str, tuple[object, Layer | Literal["derived"]]] = {}
        if not user.parse_ok:
            # Every restrictive key is held, patterns included: resolve each through ``kept``.
            self._kept = kept
            return
        # Only the invalid restrictive keys are held. Their values are fixed now, so a parsed
        # snapshot never holds a reference to an older one and the chain stays short.
        for key in self._invalid:
            spec = registry.lookup(key)
            if spec is not None and spec.restrictive:
                self._kept_values[key] = _held(kept, key, spec)

    @property
    def user_layer(self) -> LoadedLayer:
        return self._user

    @property
    def corpus_layer(self) -> LoadedLayer | None:
        """The corpus layer this snapshot resolves with, after the cross-key checks of
        ``with_corpus`` (its ``ignored`` lists every row not applied); ``None`` without one."""
        return self._corpus

    def with_corpus(self, layer: LoadedLayer, *, log: bool = True) -> ConfigSnapshot:
        """This snapshot with ``layer`` as its corpus layer (CFG-003, CFG-006).

        The new snapshot shares the registry, the user layer and the kept snapshot; this one
        is unchanged. A snapshot that already has a corpus layer has it replaced. Owners' rules
        over other keys (CFG-103) are checked here, on the corpus layer over this snapshot's
        effective values: a key whose validator fails, and every key of a rule that the
        effective values break, is ignored as ``invalid_value`` and the layer below applies; the
        checks repeat until a pass ignores nothing, so every rule holds at once (U14-R1). Each
        pass checks every rule on one view and ignores the keys of every broken rule together,
        so the order the rules are registered in changes nothing (U14-S2).
        Facts of ``corpus_meta`` are never dropped (CFG-037). ``log=False`` (a write's check,
        not a load) logs no ignored key.
        """
        base = self._attach(None)
        values = dict(layer.values)
        ignored = list(layer.ignored)
        added: list[IgnoredKey] = []

        def drop(key: str) -> None:
            del values[key]
            item = IgnoredKey(key, "corpus", "invalid_value")
            ignored.append(item)
            added.append(item)

        def trial() -> _SafeView:
            frozen = LoadedLayer(dict(values), tuple(ignored), layer.unknown, True)
            return _SafeView(base._attach(frozen))

        # Every check of a pass reads one view, the values the pass started with, and the keys
        # of every broken check are dropped together in key order, so the result does not
        # depend on the order of the rules or of the rows (U14-S2). A drop changes the effective
        # value of a key that other rules may share (`target_tokens` is in two), so the pass
        # repeats until one drops nothing and every rule holds at once (U14-R1). Each pass that
        # repeats drops at least one key, so it ends; a dropped key is listed once.
        while True:
            view = trial()
            broken: set[str] = set()
            for key in values:
                spec = self._registry.lookup(key)
                if spec is None or spec.validator is None or is_fact_key(key):
                    continue
                try:
                    self._registry.validate(key, values[key], "corpus", view=view, cross_key=False)
                except RagError:
                    broken.add(key)
            for rule in self._registry.rules():
                present = [k for k in rule.keys if k in values and not is_fact_key(k)]
                if present and not rule.holds(view):
                    broken.update(present)
            if not broken:
                break
            for key in sorted(broken):
                drop(key)
        if not added:
            return base._attach(layer)
        if log:
            log_ignored(added, str(getattr(layer, "corpus_id", "") or "-"))
        final = dataclasses.replace(layer, values=values, ignored=tuple(ignored))
        return base._attach(final)

    def _attach(self, layer: LoadedLayer | None) -> ConfigSnapshot:
        new = copy.copy(self)
        new._corpus = layer
        new._corpus_invalid = (
            frozenset()
            if layer is None
            else frozenset(i.key for i in layer.ignored if i.reason != "unknown")
        )
        return new

    def _spec(self, key: str) -> tuple[str, KeySpec]:
        try:
            canonical = canonical_key(parse_key(key))
        except ValueError:
            canonical = key
        spec = self._registry.lookup(canonical)
        if spec is None:
            raise make_error(
                "CFG_KEY_UNKNOWN",
                key=canonical[:100],
                detail={"suggestions": self._registry.suggestions(key)},
            )
        return canonical, spec

    def _is_held(self, canonical: str, spec: KeySpec) -> bool:
        return spec.restrictive and (not self._user.parse_ok or canonical in self._invalid)

    def _held_by_corpus(self, canonical: str, spec: KeySpec) -> bool:
        return spec.restrictive and canonical in self._corpus_invalid

    def held(self, key: str) -> bool:
        """True when ``key`` is restrictive and has no valid value to read (CFG-116): in the
        user layer, or in the corpus layer of this snapshot (CFG-352)."""
        canonical, spec = self._spec(key)
        return self._is_held(canonical, spec) or self._held_by_corpus(canonical, spec)

    def _resolve(self, key: str) -> tuple[object, Layer | Literal["derived"]]:
        canonical, spec = self._spec(key)
        corpus = self._corpus
        if corpus is None:
            return self._resolve_lower(canonical, spec)
        if self._held_by_corpus(canonical, spec):
            # A key held by its corpus row takes its held value (CFG-352). That value is the
            # strict direction of a key that has one and the default of a number, so it is not
            # always the strictest value; P3's per-key order and refusal complete this (CH-084).
            return copy.deepcopy(spec.held_value), "default"
        if canonical not in corpus.values:
            return self._resolve_lower(canonical, spec)
        value = corpus.values[canonical]
        lower, source = self._resolve_lower(canonical, spec)
        if self._is_held(canonical, spec):
            return _stricter(spec, (lower, source), value)
        if spec.type == "table" and isinstance(lower, dict) and isinstance(value, dict):
            return {**lower, **copy.deepcopy(value)}, "corpus"
        return copy.deepcopy(value), "corpus"

    def _resolve_lower(
        self, canonical: str, spec: KeySpec
    ) -> tuple[object, Layer | Literal["derived"]]:
        """The value of the layers below the corpus layer: M0's resolution."""
        if self._is_held(canonical, spec):
            if canonical in self._kept_values:
                value, source = self._kept_values[canonical]
                return copy.deepcopy(value), source
            return _held(self._kept, canonical, spec)
        default, source = self._registry.default_for(canonical, self)
        if canonical in self._user.values:
            value = self._user.values[canonical]
            if spec.type == "table" and isinstance(default, dict) and isinstance(value, dict):
                return {**copy.deepcopy(default), **copy.deepcopy(value)}, "user"
            return copy.deepcopy(value), "user"
        return copy.deepcopy(default), source

    def get(self, key: str) -> object:
        """The effective value of ``key``. Never fails for a known key (CFG-350)."""
        return self._resolve(key)[0]

    def source(self, key: str) -> Layer | Literal["derived"]:
        """The layer that supplied the value; ``derived`` for a derived default (CFG-014)."""
        return self._resolve(key)[1]


class _SafeView:
    """A snapshot as the ``EffectiveView`` an owner's rule reads: ``None`` for a key the
    registry does not know, as the user layer's check gives (``userfile._View``)."""

    def __init__(self, snap: ConfigSnapshot) -> None:
        self._snap = snap

    def get(self, key: str) -> object:
        try:
            return self._snap.get(key)
        except RagError:
            return None


def _stricter(
    spec: KeySpec,
    lower: tuple[object, Layer | Literal["derived"]],
    value: object,
) -> tuple[object, Layer | Literal["derived"]]:
    """A key held by the user layer against a valid corpus value (CFG-118): the stricter of
    the two. For a ``bool`` key the stricter is the one equal to the held value. Other types
    have no order before P3: equal values apply, and unequal ones fail closed to the key's
    held value (CFG-116, D-105). The held value is the strict direction where the key has
    one, but the default for a number and ``[]`` for a list, so a stricter corpus value can
    be lost here; P3's per-key order and the refusal of ingestion while a key is held replace
    this (CH-084)."""
    if spec.type == "bool":
        if lower[0] == spec.held_value:
            return lower
        return copy.deepcopy(value), "corpus"
    if lower[0] == value or value == spec.held_value:
        return copy.deepcopy(value), "corpus"
    if lower[0] == spec.held_value:
        return lower
    return copy.deepcopy(spec.held_value), "default"


def _held(
    kept: ConfigSnapshot | None, key: str, spec: KeySpec
) -> tuple[object, Layer | Literal["derived"]]:
    """A held key's value: its effective value in ``kept``, or its held value when the process
    has no valid value for it (CFG-118; CFG-112, D-062)."""
    if kept is None:
        return copy.deepcopy(spec.held_value), "default"
    return kept._resolve(key)
