"""The key registry: one place that knows every configuration key (spec 12 section 6).

``KeySpec`` records what CFG-100 lists for a key or key pattern. ``KeyRegistry.validate``
is the one code path that checks a value for every layer and every writer (CFG-100,
CFG-120, CFG-121). Placeholder segments (``<role>``, ``<switch>``, ``<type>``, ``<name>``)
are checked as CFG-043 says; ``<corpus_id>`` and ``<format_id>`` apply from M1 and are
refused here.
"""

from __future__ import annotations

import difflib
import math
from collections.abc import Callable, Iterable, Mapping
from dataclasses import dataclass
from typing import Literal, Protocol

from retrellysrag.config.keys import (
    KeyType,
    KeyValueError,
    canonical_key,
    from_json_value,
    parse_key,
)
from retrellysrag.model.errors import make_error

__all__ = [
    "CONFLICT_TYPES",
    "ROLES",
    "SWITCHES",
    "CrossKeyRule",
    "Derived",
    "EffectiveView",
    "KeyRegistry",
    "KeySpec",
    "KeyType",
    "Layer",
    "ResolveContext",
    "default_registry",
]

Layer = Literal["default", "user", "corpus", "project", "call"]
KeyClass = Literal["A", "B", "S", "T", "F", "L", "P", "V"]
TakesEffect = Literal["connection", "job", "restart", "call"]

# Master section 7 (model roles), 6.2 (capability switches) and 8.4 (conflict types).
ROLES: tuple[str, ...] = (
    "embed",
    "rerank",
    "nli",
    "ner",
    "classify",
    "query_assist",
    "prefix",
    "extract",
    "summarize",
    "judge",
    "synthesize",
    "vision",
    "eval_judge",
)
SWITCHES: tuple[str, ...] = (
    "index.lexical",
    "index.dense",
    "retrieve.fusion",
    "retrieve.parent_expansion",
    "rerank.enabled",
    "query.multi_phrasing",
    "query.weak_result_signals",
    "enrich.context_prefix",
    "query.iterative",
    "graph.entities",
    "graph.walk",
    "graph.communities",
    "query.community_pass",
    "graph.llm_extraction",
    "graph.entity_merging",
    "summaries.community_reports",
    "query.global_search",
    "query.follow_ups",
    "conflicts.detection",
)
CONFLICT_TYPES: tuple[str, ...] = (
    "outdated_vs_current",
    "scope_difference",
    "authority_gap",
    "opinion",
    "ambiguous_question",
    "error",
    "unresolved",
    "intra_document",
)

_BARE_CHARS = frozenset("ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz0123456789_-")

# Placeholder name -> test of one segment. `conflicts.detection` is the `conflicts` key of
# that name, not a `tiers.switches` key (CFG-041), so `<switch>` does not match it.
_PLACEHOLDERS: dict[str, Callable[[str], bool]] = {
    "role": lambda s: s in ROLES,
    "switch": lambda s: s in SWITCHES and s != "conflicts.detection",
    "type": lambda s: s in CONFLICT_TYPES,
    "name": lambda s: bool(s) and all(c in _BARE_CHARS for c in s),
}

_MAX_KEY_IN_MESSAGE = 100


class EffectiveView(Protocol):
    """Effective values of keys, as a resolver or a write's preview gives them."""

    def get(self, key: str) -> object: ...


ResolveContext = EffectiveView


@dataclass(frozen=True)
class Derived:
    """A derived default (CFG-014): computed when no layer holds a value."""

    rule: str
    compute: Callable[[ResolveContext], object]


@dataclass(frozen=True, eq=False)
class CrossKeyRule:
    """A rule of an owner over several keys, checked on effective values (CFG-103).

    ``holds`` is true when the values satisfy the rule; ``expected`` states the relation (for
    ``detail.expected``). The spec of every key in ``keys`` carries the same rule object. A
    write that breaks the rule is refused; at load, when a layer's effective values break it,
    every key of the rule that layer sets is ignored (CFG-103, CFG-110).
    """

    keys: tuple[str, ...]
    holds: Callable[[EffectiveView], bool]
    expected: str
    owner: str


@dataclass(frozen=True)
class KeySpec:
    """What the registry records per key or key pattern (CFG-100)."""

    key: str  # canonical form; a pattern holds <role>, <switch>, <type> or <name>
    type: KeyType
    default: object | Derived
    basis: Literal["LIT", "CAL", "none"]  # MST-026; "none" only for non-numeric defaults
    layers: frozenset[Layer]  # always includes "default"
    klass: KeyClass
    aq: bool
    takes_effect: TakesEffect
    enum: tuple[str, ...] | None = None
    minimum: float | None = None
    maximum: float | None = None
    item_type: KeyType | None = None
    layer_values: Mapping[Layer, tuple[object, ...]] | None = None
    restrictive: bool = False
    held_value: object | None = None
    validator: Callable[[object, EffectiveView], str | None] | None = None
    rules: tuple[CrossKeyRule, ...] = ()
    owner: str = ""  # the requirement or spec section that names the key

    def __post_init__(self) -> None:
        if "default" not in self.layers:
            raise ValueError(f"{self.key}: layers must include 'default'")
        for rule in self.rules:
            if self.key not in rule.keys:
                raise ValueError(f"{self.key}: carries a cross-key rule that does not name it")
        if self.type == "enum" and not self.enum:
            raise ValueError(f"{self.key}: an enum key needs its values")
        if self.restrictive and self.held_value is None:
            raise ValueError(f"{self.key}: a restrictive key needs a held value (CFG-116)")
        numeric = isinstance(self.default, int | float) and not isinstance(self.default, bool)
        if numeric and self.basis == "none":
            raise ValueError(f"{self.key}: a numeric default is labelled LIT or CAL (MST-026)")
        for seg in self.segments:
            if seg.startswith("<") and seg.endswith(">"):
                name = seg[1:-1]
                if name not in _PLACEHOLDERS:
                    raise ValueError(f"{self.key}: placeholder {seg} is not checked before M1")

    @property
    def segments(self) -> tuple[str, ...]:
        """Pattern segments; a pattern never holds a quoted segment."""
        return tuple(self.key.split("."))

    def matches(self, segments: tuple[str, ...]) -> int | None:
        """Number of placeholders used when ``segments`` match this key, else ``None``."""
        mine = self.segments
        if len(mine) != len(segments):
            return None
        used = 0
        for pat, seg in zip(mine, segments, strict=True):
            if pat.startswith("<") and pat.endswith(">"):
                if not _PLACEHOLDERS[pat[1:-1]](seg):
                    return None
                used += 1
            elif pat != seg:
                return None
        return used


class _DefaultsView:
    """Defaults of every key; stands in for the effective values when no view is given."""

    def __init__(self, registry: KeyRegistry) -> None:
        self._registry = registry

    def get(self, key: str) -> object:
        spec = self._registry.lookup(key)
        if spec is None:
            return None
        return self._registry.default_for(key, self)[0]


class _Overlay:
    """A view with one key replaced by the value a write would produce (CFG-103)."""

    def __init__(self, base: EffectiveView, segments: tuple[str, ...], value: object) -> None:
        self._base = base
        self._segments = segments
        self._value = value

    def get(self, key: str) -> object:
        try:
            if parse_key(key) == self._segments:
                return self._value
        except ValueError:
            pass
        return self._base.get(key)


def _expected(spec: KeySpec) -> str:
    """The expected type or range, for ``detail.expected`` (CFG-121)."""
    t = spec.type
    if t == "enum":
        return "one of: " + ", ".join(spec.enum or ())
    if t in ("int", "number"):
        word = "integer" if t == "int" else "number"
        if spec.minimum is not None and spec.maximum is not None:
            return f"{word} from {spec.minimum:g} to {spec.maximum:g}"
        if spec.minimum is not None:
            return f"{word} of at least {spec.minimum:g}"
        if spec.maximum is not None:
            return f"{word} of at most {spec.maximum:g}"
        return word
    names = {"bool": "boolean", "text": "text", "date": "date YYYY-MM-DD"}
    if t in names:
        return names[t]
    inner = {"int": "integers", "number": "numbers", "bool": "booleans", "text": "text"}
    if t == "list":
        return "list of " + inner.get(spec.item_type or "", "values")
    return "table of " + inner.get(spec.item_type or "", "values")


def _shorten(text: str) -> str:
    return text if len(text) <= _MAX_KEY_IN_MESSAGE else text[:_MAX_KEY_IN_MESSAGE] + "..."


class KeyRegistry:
    """Looks keys up and validates values (CFG-100, CFG-121)."""

    def __init__(self, specs: Iterable[KeySpec]) -> None:
        self._specs: list[KeySpec] = []
        seen: set[str] = set()
        for spec in specs:
            if spec.key in seen:
                raise ValueError(f"duplicate key {spec.key!r}")
            seen.add(spec.key)
            self._specs.append(spec)
        self._rules: list[CrossKeyRule] = []
        for spec in self._specs:
            for rule in spec.rules:
                if any(rule is have for have in self._rules):
                    continue
                for name in rule.keys:
                    other = self.lookup(name)
                    if other is None or not any(r is rule for r in other.rules):
                        raise ValueError(f"{spec.key}: rule key {name!r} does not carry the rule")
                self._rules.append(rule)
        for spec in self._specs:
            if not isinstance(spec.default, Derived):
                try:
                    self._normalize(spec, spec.default)
                except KeyValueError as exc:
                    raise ValueError(
                        f"{spec.key}: default does not parse as {spec.type} ({exc.expected})"
                    ) from exc

    def keys(self) -> list[KeySpec]:
        return list(self._specs)

    def rules(self) -> list[CrossKeyRule]:
        """The cross-key rules of the keys, each once (CFG-103)."""
        return list(self._rules)

    def lookup(self, key: str) -> KeySpec | None:
        """The spec of ``key`` (text in TOML key syntax), matching patterns; ``None`` for an
        unknown key, a wrong case or a placeholder that does not match (CFG-043)."""
        try:
            segments = parse_key(key)
        except ValueError:
            return None
        return self._lookup_segments(segments)

    def _lookup_segments(self, segments: tuple[str, ...]) -> KeySpec | None:
        best: tuple[int, KeySpec] | None = None
        for spec in self._specs:
            used = spec.matches(segments)
            if used is not None and (best is None or used < best[0]):
                best = (used, spec)
        return best[1] if best else None

    def suggestions(self, key: str, n: int = 3) -> list[str]:
        """Up to ``n`` nearest known key names (CFG-121, ``n`` is 3 ``[CAL]``)."""
        try:
            text = canonical_key(parse_key(key))
        except ValueError:
            text = key
        return difflib.get_close_matches(text, [s.key for s in self._specs], n=n, cutoff=0.6)

    def default_for(
        self, key: str, ctx: ResolveContext
    ) -> tuple[object, Literal["default", "derived"]]:
        """The default of ``key`` and its source. A derived default is computed from ``ctx``
        (CFG-014). ``KeyError`` for an unknown key."""
        spec = self.lookup(key)
        if spec is None:
            raise KeyError(key)
        if isinstance(spec.default, Derived):
            return spec.default.compute(ctx), "derived"
        return spec.default, "default"

    def validate(
        self,
        key: str,
        value: object,
        layer: Layer,
        view: EffectiveView | None = None,
        *,
        cross_key: bool = True,
    ) -> object:
        """Check a write of ``value`` to ``key`` in ``layer`` and return the normalized value.

        ``view`` gives the effective values of the other keys for the cross-key rules of
        CFG-103; the registry's defaults stand in when it is ``None``. ``cross_key=False`` skips
        the ``CrossKeyRule`` checks, for a load, which applies them to the layer as a whole.
        Raises ``RagError`` ``CFG_KEY_UNKNOWN``, ``CFG_KEY_NOT_WRITABLE`` or
        ``CFG_VALUE_INVALID`` (CFG-121). Nothing is stored.
        """
        try:
            segments = parse_key(key)
        except ValueError:
            segments = None
        spec = self._lookup_segments(segments) if segments is not None else None
        shown = _shorten(canonical_key(segments) if segments else key)
        if spec is None or segments is None:
            raise make_error(
                "CFG_KEY_UNKNOWN", key=shown, detail={"suggestions": self.suggestions(key)}
            )
        if layer not in spec.layers or layer == "default":
            raise make_error(
                "CFG_KEY_NOT_WRITABLE",
                key=shown,
                detail={
                    "reason": "layer",
                    "layer": layer,
                    "allowed_layers": sorted(spec.layers - {"default"}),
                },
            )

        def invalid(expected: str) -> Exception:
            return make_error("CFG_VALUE_INVALID", key=shown, detail={"expected": expected})

        try:
            normalized = self._normalize(spec, value)
        except KeyValueError as exc:
            raise invalid(_expected(spec)) from exc
        if spec.layer_values and layer in spec.layer_values:
            allowed = spec.layer_values[layer]
            if normalized not in allowed:
                raise invalid(f"one of: {', '.join(str(a) for a in allowed)} (layer {layer})")
        if spec.validator is not None:
            overlay = _Overlay(view or _DefaultsView(self), segments, normalized)
            problem = spec.validator(normalized, overlay)
            if problem:
                raise invalid(problem)
        if cross_key:
            for rule in spec.rules:
                if not rule.holds(_Overlay(view or _DefaultsView(self), segments, normalized)):
                    raise invalid(rule.expected)
        return normalized

    def check_rules(self, key: str, value: object, view: EffectiveView | None = None) -> None:
        """Check only the cross-key rules of ``key`` taking ``value`` (CFG-103).

        For an unset, whose key falls to the layer below: every writer validates (CFG-120).
        Raises ``CFG_VALUE_INVALID`` when a rule breaks; nothing is stored.
        """
        segments = parse_key(key)
        spec = self._lookup_segments(segments)
        if spec is None:
            return
        for rule in spec.rules:
            if not rule.holds(_Overlay(view or _DefaultsView(self), segments, value)):
                raise make_error(
                    "CFG_VALUE_INVALID",
                    key=_shorten(canonical_key(segments)),
                    detail={"expected": rule.expected},
                )

    def _normalize(self, spec: KeySpec, value: object) -> object:
        out = from_json_value(value, spec.type)
        expected = _expected(spec)
        if spec.type == "enum" and out not in (spec.enum or ()):
            raise KeyValueError(expected)
        if spec.type in ("int", "number"):
            assert isinstance(out, int | float)
            if isinstance(out, float) and not math.isfinite(out):
                raise KeyValueError(expected)
            if spec.minimum is not None and out < spec.minimum:
                raise KeyValueError(expected)
            if spec.maximum is not None and out > spec.maximum:
                raise KeyValueError(expected)
        if spec.type == "list" and spec.item_type is not None:
            assert isinstance(out, list)
            out = [self._item(spec, v, expected) for v in out]
        if spec.type == "table" and spec.item_type is not None:
            assert isinstance(out, dict)
            out = {str(k): self._item(spec, v, expected) for k, v in out.items()}
        return out

    @staticmethod
    def _item(spec: KeySpec, value: object, expected: str) -> object:
        assert spec.item_type is not None
        try:
            return from_json_value(value, spec.item_type)
        except KeyValueError as exc:
            raise KeyValueError(expected) from exc


def default_registry() -> KeyRegistry:
    """The registry of the M0 keys (``keys_m0``)."""
    from retrellysrag.config.keys_m0 import M0_SPECS

    return KeyRegistry(M0_SPECS)
