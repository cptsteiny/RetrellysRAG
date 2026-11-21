"""Layer resolution: the effective value of a key (spec 12 section 2).

M0 has two layers, the registry defaults and the user file. ``ConfigSnapshot`` is
immutable: a caller that reads configuration takes one per query or job step (CFG-006).
Merging follows CFG-010 to CFG-014: a scalar or a list of the user layer replaces the
default whole; a table merges per leaf; a derived default is computed when no layer holds
a value. A restrictive key whose value cannot be read is held (CFG-116): it takes the
effective value it had at the last valid user layer the process read, a stated value or the
default (CFG-118, D-070 (1)), or, with none, its held value (CFG-112, D-062).
"""

from __future__ import annotations

import copy
from collections.abc import Mapping
from dataclasses import dataclass, field
from typing import Literal

from retrellysrag.config.keys import canonical_key, parse_key
from retrellysrag.config.registry import KeyRegistry, KeySpec, Layer
from retrellysrag.config.userfile import LoadedLayer
from retrellysrag.model.errors import make_error

__all__ = ["ConfigSnapshot", "KeptValues"]


@dataclass(frozen=True)
class KeptValues:
    """What the process last read validly for each key (CFG-118, D-070 (1)).

    ``values`` holds the keys whose last valid value came from the user layer. Once a load has
    succeeded (``loaded``), every other key's last valid value is its default, except the keys
    in ``never_valid``, which had an invalid value at every load that succeeded. Before any
    successful load nothing is kept and a held key takes its held value (CFG-112, D-062).
    """

    values: Mapping[str, object] = field(default_factory=dict)
    loaded: bool = False
    never_valid: frozenset[str] = frozenset()

    def after_load(self, layer: LoadedLayer) -> KeptValues:
        """The kept values after ``layer`` parsed: its valid values replace the kept ones, a
        key absent from it is at its default, and an invalid key keeps what it had."""
        if not layer.parse_ok:
            return self
        values = dict(layer.values)
        never: set[str] = set()
        for key in {i.key for i in layer.ignored if i.reason != "unknown"}:
            if key in self.values:
                values[key] = self.values[key]
            elif not self.loaded or key in self.never_valid:
                never.add(key)
        return KeptValues(values, True, frozenset(never))


class ConfigSnapshot:
    """The effective values of every key for one load of the layers."""

    def __init__(
        self,
        registry: KeyRegistry,
        user: LoadedLayer,
        kept: KeptValues | None = None,
    ) -> None:
        self._registry = registry
        self._user = user
        self._kept = kept if kept is not None else KeptValues()
        self._invalid = frozenset(i.key for i in user.ignored if i.reason != "unknown")

    @property
    def user_layer(self) -> LoadedLayer:
        return self._user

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

    def held(self, key: str) -> bool:
        """True when ``key`` is restrictive and has no valid value to read (CFG-116)."""
        canonical, spec = self._spec(key)
        return self._is_held(canonical, spec)

    def _resolve(self, key: str) -> tuple[object, Layer | Literal["derived"]]:
        canonical, spec = self._spec(key)
        held = self._is_held(canonical, spec)
        if held and canonical in self._kept.values:
            return copy.deepcopy(self._kept.values[canonical]), "user"
        if held and (not self._kept.loaded or canonical in self._kept.never_valid):
            return copy.deepcopy(spec.held_value), "default"
        default, source = self._registry.default_for(canonical, self)
        if held:  # the default was its last valid value
            return copy.deepcopy(default), source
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
