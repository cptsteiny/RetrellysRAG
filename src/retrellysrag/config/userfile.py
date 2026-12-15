"""Reading the user layer: ``config.toml`` in the data home (spec 12 section 3.1).

The file is read with the standard-library TOML parser and never executed (CFG-030). A
UTF-8 byte-order mark is tolerated (a Windows editor adds one). Loading never aborts on
one bad key (CFG-110): an unknown key, a key outside its allowed layers and a value that
fails validation are each ignored and listed, and an unknown key is kept so that a rewrite
retains it (CFG-111). A file that cannot be read or parsed is an unparseable layer
(CFG-112, CFG-351): ``parse_ok`` is false and it holds no values.
"""

from __future__ import annotations

import tomllib
from collections.abc import Collection, Mapping
from dataclasses import dataclass
from pathlib import Path
from typing import Literal

from retrellysrag.config.keys import canonical_key, parse_key
from retrellysrag.config.registry import KeyRegistry, Layer
from retrellysrag.model.errors import RagError

__all__ = [
    "BOM",
    "IgnoredKey",
    "LoadedLayer",
    "load_user_file",
    "parse_user_bytes",
]

BOM = b"\xef\xbb\xbf"

Reason = Literal["unknown", "wrong_layer", "invalid_value"]


@dataclass(frozen=True)
class IgnoredKey:
    """A key found in a layer and not applied (CFG-110). Never carries the value."""

    key: str
    layer: Layer
    reason: Reason


@dataclass(frozen=True)
class LoadedLayer:
    """What one layer holds after validation.

    ``values`` maps canonical keys to normalized values; ``unknown`` maps the canonical
    names of unknown keys to their raw values (kept for a rewrite, CFG-111).
    """

    values: Mapping[str, object]
    ignored: tuple[IgnoredKey, ...]
    unknown: Mapping[str, object]
    parse_ok: bool


UNPARSEABLE = LoadedLayer({}, (), {}, False)
EMPTY = LoadedLayer({}, (), {}, True)


class _View:
    """Effective values while one file is checked: the file's valid values over the defaults."""

    def __init__(self, registry: KeyRegistry, values: Mapping[str, object]) -> None:
        self._registry = registry
        self._values = values

    def get(self, key: str) -> object:
        try:
            canonical = canonical_key(parse_key(key))
        except ValueError:
            return None
        if canonical in self._values:
            return self._values[canonical]
        if self._registry.lookup(key) is None:
            return None
        return self._registry.default_for(key, self)[0]


def _flatten(
    doc: Mapping[str, object], registry: KeyRegistry
) -> tuple[dict[str, object], dict[str, object]]:
    """Split a parsed document into candidate registry keys and unknown keys."""
    found: dict[str, object] = {}
    unknown: dict[str, object] = {}

    def walk(node: Mapping[str, object], path: tuple[str, ...]) -> None:
        for name, value in node.items():
            here = (*path, name)
            if registry.lookup(canonical_key(here)) is not None:
                found[canonical_key(here)] = value
            elif isinstance(value, Mapping):
                walk(value, here)
            else:
                unknown[canonical_key(here)] = value

    walk(doc, ())
    return found, unknown


def parse_user_bytes(
    raw: bytes, registry: KeyRegistry, *, wrong_layer_keys: Collection[str] = ()
) -> LoadedLayer:
    """Parse and validate the bytes of a user file. Unparseable bytes give ``UNPARSEABLE``.

    ``wrong_layer_keys`` names keys that this file may not hold although the registry allows
    the user layer, such as ``data.home`` in a redirected data home (CFG-053). Owners'
    validators and cross-key rules are checked on the file's values over the defaults until
    every rule holds at once (CFG-103, U14-R1); each pass checks every rule on one view and
    drops the keys of every broken rule together, so the order the rules are registered in
    changes nothing (U14-S2).
    """
    if raw.startswith(BOM):
        raw = raw[len(BOM) :]
    try:
        doc = tomllib.loads(raw.decode("utf-8"))
    except (UnicodeDecodeError, tomllib.TOMLDecodeError, RecursionError):
        return UNPARSEABLE
    found, unknown = _flatten(doc, registry)
    ignored: list[IgnoredKey] = [IgnoredKey(k, "user", "unknown") for k in unknown]
    values: dict[str, object] = {}
    barred = set(wrong_layer_keys)
    for key, value in found.items():
        if key in barred:
            ignored.append(IgnoredKey(key, "user", "wrong_layer"))
            continue
        try:
            # Cross-key rules are checked below, on the layer's values as a whole (CFG-103).
            values[key] = registry.validate(key, value, "user", cross_key=False)
        except RagError as exc:
            reason: Reason = (
                "wrong_layer" if exc.code == "CFG_KEY_NOT_WRITABLE" else "invalid_value"
            )
            ignored.append(IgnoredKey(key, "user", reason))
    # Owners' validators and cross-key rules (CFG-103) are checked on the file's own valid values
    # over the defaults. A rule over several keys that the effective values break: this layer
    # is the highest that sets any of them, so each of its keys that the layer sets is ignored
    # and the layer below supplies it (CFG-103, CFG-110; STO-199). Every check of a pass reads
    # one view, the values the pass started with, and the keys of every broken check are
    # dropped together in key order, so the result does not depend on the order of the rules
    # or of the file's keys (U14-S2). A drop changes the effective value of a key that other
    # rules may share (`target_tokens` is in two), so the pass is repeated until one drops
    # nothing and every rule holds at once (U14-R1). Each pass that repeats drops at least one
    # key, so it ends; a dropped key is listed once.
    while True:
        view = _View(registry, dict(values))
        broken: set[str] = set()
        for key in values:
            spec = registry.lookup(key)
            if spec is not None and spec.validator is not None:
                try:
                    registry.validate(key, values[key], "user", view=view, cross_key=False)
                except RagError:
                    broken.add(key)
        for rule in registry.rules():
            present = [k for k in rule.keys if k in values]
            if present and not rule.holds(view):
                broken.update(present)
        if not broken:
            break
        for key in sorted(broken):
            del values[key]
            ignored.append(IgnoredKey(key, "user", "invalid_value"))
    return LoadedLayer(values, tuple(ignored), unknown, True)


def load_user_file(
    path: Path, registry: KeyRegistry, *, wrong_layer_keys: Collection[str] = ()
) -> LoadedLayer:
    """Read ``path``. A missing file is an empty layer (CFG-030, CFG-351); a file that cannot
    be read is unparseable (CFG-351). Reading creates nothing."""
    try:
        raw = Path(path).read_bytes()
    except FileNotFoundError:
        return EMPTY
    except OSError:
        return UNPARSEABLE
    return parse_user_bytes(raw, registry, wrong_layer_keys=wrong_layer_keys)
