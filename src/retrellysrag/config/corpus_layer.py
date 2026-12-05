"""The corpus configuration layer: the rows of `corpus_settings` (spec 12 sections 2 and 4).

A corpus layer applies only to an operation that names its corpus (CFG-003). Its rows are
`(key, value_json)` pairs read inside the caller's read transaction (CFG-006, CFG-035); this
module never reads a database and imports nothing from `storage`. Loading never aborts on one
bad row (CFG-110, CFG-352): an unknown key, a key outside its layers and a value that is not
JSON or fails validation are each ignored and listed with the corpus named, and an unknown key
is kept (CFG-111).

Two kinds of fact live in `corpus_meta`, never in `corpus_settings` (CFG-037): the fixed facts
(`corpus_uid`; `sizing_tokenizer` shown as `ingest.chunk.tokenizer`; COR-003) and the embedder
assignment (`embed_assignment` shown as `models.assign.embed.provider` and `.model`). The layer
shows them as read-only entries; a row of one of their keys is ignored as `wrong_layer`, and a
write is refused. The layer never holds machine-local or security data (CFG-036): a row under
a barred prefix is ignored, and a write is refused.

Logging follows CFG-354: the count of keys read and each ignored key with key, layer, reason
and the corpus id, never a value.
"""

from __future__ import annotations

import json
import logging
from collections.abc import Iterable, Mapping
from dataclasses import dataclass
from types import MappingProxyType

from retrellysrag.config.keys import canonical_key, parse_key, to_json_value
from retrellysrag.config.registry import EffectiveView, KeyRegistry, default_registry
from retrellysrag.config.userfile import IgnoredKey, LoadedLayer, Reason
from retrellysrag.model.errors import RagError, make_error
from retrellysrag.model.notices import Notice, make_notice
from retrellysrag.model.records import CorpusMeta

__all__ = [
    "CORPUS_BARRED_PREFIXES",
    "FIXED_KEYS",
    "META_KEYS",
    "CorpusLayer",
    "affects_queries",
    "check_corpus_write",
    "corpus_layer",
    "corpus_notices",
    "is_fact_key",
]

_log = logging.getLogger(__name__)

# Configuration key -> the `corpus_meta` row that holds it (CFG-037, COR-003).
FIXED_KEYS: Mapping[str, str] = MappingProxyType(
    {"ingest.chunk.tokenizer": "sizing_tokenizer", "corpus_uid": "corpus_uid"}
)
META_KEYS: Mapping[str, str] = MappingProxyType(
    {
        "models.assign.embed.provider": "embed_assignment",
        "models.assign.embed.model": "embed_assignment",
    }
)
# Keys the corpus layer never holds (CFG-036): the per-corpus cloud permission (registry,
# machine-local, COR-064), budgets, access rules, provider and credential data. A prefix that
# ends with a dot covers every key under that segment; one without covers the key itself and
# every key under it.
CORPUS_BARRED_PREFIXES: tuple[str, ...] = (
    "privacy.cloud_permission",
    "budgets.",
    "access.",
    "providers.",
)

_MAX_KEY_SHOWN = 100  # as the user layer's notices and logs cut a key (CFG-110)
_META_OWNER = "model_assign"  # the only writer of `embed_assignment` (CFG-037, MOD-152)


@dataclass(frozen=True)
class CorpusLayer(LoadedLayer):
    """A `LoadedLayer` that knows the corpus it was read from, for logs and notices."""

    corpus_id: str = ""


def _short(key: str) -> str:
    return key if len(key) <= _MAX_KEY_SHOWN else key[:_MAX_KEY_SHOWN] + "..."


def _parse(key: str) -> tuple[str, tuple[str, ...] | None]:
    """The canonical text of ``key`` and its segments; the text itself and ``None`` when it
    does not parse as a key."""
    try:
        segments = parse_key(key)
    except ValueError:
        return key, None
    return canonical_key(segments), segments


def _barred(segments: tuple[str, ...]) -> bool:
    for prefix in CORPUS_BARRED_PREFIXES:
        head = tuple(prefix.rstrip(".").split("."))
        if segments[: len(head)] == head:
            return True
    return False


def is_fact_key(key: str) -> bool:
    """True for a key shown from `corpus_meta` (CFG-037): fixed or the embedder assignment."""
    canonical, _ = _parse(key)
    return canonical in FIXED_KEYS or canonical in META_KEYS


def _raw(value_json: str) -> object:
    """The value of an unknown row as kept (CFG-111): decoded when it is JSON, else the text."""
    try:
        return json.loads(value_json)
    except (ValueError, TypeError, RecursionError):
        return value_json


def _dump(value: object) -> str:
    """The stored JSON form of a normalized value (CFG-035, CFG-042)."""
    return json.dumps(
        to_json_value(value), ensure_ascii=False, separators=(",", ":"), allow_nan=False
    )


def _fact_candidates(meta: CorpusMeta | None, facts: Mapping[str, str]) -> dict[str, object]:
    """Configuration key -> value of each fact present (CFG-037)."""
    out: dict[str, object] = {}
    if meta is not None:
        out["corpus_uid"] = meta.corpus_uid
    if "sizing_tokenizer" in facts:
        out["ingest.chunk.tokenizer"] = facts["sizing_tokenizer"]
    if "embed_assignment" in facts:
        try:
            assignment = json.loads(facts["embed_assignment"])
        except (ValueError, TypeError, RecursionError):
            assignment = None
        if isinstance(assignment, Mapping):
            for key in META_KEYS:
                field = key.rsplit(".", 1)[1]
                if field in assignment:
                    out[key] = assignment[field]
        else:
            _log.warning("corpus fact unreadable fact=embed_assignment")
    return out


def corpus_layer(
    rows: Iterable[tuple[str, str]],
    *,
    corpus_id: str,
    meta: CorpusMeta | None,
    facts: Mapping[str, str] = MappingProxyType({}),
    registry: KeyRegistry | None = None,
    log: bool = True,
) -> LoadedLayer:
    """Validate the rows of one corpus's `corpus_settings` and its `corpus_meta` facts.

    Per row, in the order of CFG-110: a fixed or assignment key, or one under a barred prefix,
    is `wrong_layer`; an unknown key is `unknown` (kept in ``unknown``); a key whose layers do
    not include `corpus` is `wrong_layer`; text that is not JSON, or a value that fails the
    key's validation, is `invalid_value`. Cross-key rules (CFG-103) need the effective values
    of the lower layers, so ``ConfigSnapshot.with_corpus`` checks them. A fact whose key the
    registry knows becomes a read-only value; one it does not know is skipped.

    ``log=False`` is for a write's check, which reads the layer without loading it: nothing is
    logged (CFG-354 logs a load).
    """
    reg = registry or default_registry()
    values: dict[str, object] = {}
    ignored: list[IgnoredKey] = []
    unknown: dict[str, object] = {}

    def ignore(key: str, reason: Reason) -> None:
        ignored.append(IgnoredKey(key, "corpus", reason))

    for key, value_json in rows:
        canonical, segments = _parse(key)
        if segments is None:
            unknown[canonical] = _raw(value_json)
            ignore(canonical, "unknown")
            continue
        if canonical in FIXED_KEYS or canonical in META_KEYS or _barred(segments):
            ignore(canonical, "wrong_layer")
            continue
        spec = reg.lookup(canonical)
        if spec is None:
            unknown[canonical] = _raw(value_json)
            ignore(canonical, "unknown")
            continue
        if "corpus" not in spec.layers:
            ignore(canonical, "wrong_layer")
            continue
        try:
            decoded = json.loads(value_json)
        except (ValueError, TypeError, RecursionError):
            ignore(canonical, "invalid_value")
            continue
        try:
            values[canonical] = reg.validate(canonical, decoded, "corpus", cross_key=False)
        except RagError as exc:
            ignore(
                canonical, "wrong_layer" if exc.code == "CFG_KEY_NOT_WRITABLE" else "invalid_value"
            )

    for key, raw in _fact_candidates(meta, facts).items():
        spec = reg.lookup(key)
        if spec is None:
            continue  # the registry does not know it yet (P3 registers the keys)
        try:
            values[key] = reg.validate(key, raw, "corpus", cross_key=False)
        except RagError:
            _log.warning("corpus fact unreadable key=%s corpus=%s", _short(key), corpus_id)

    layer = CorpusLayer(values, tuple(ignored), unknown, True, corpus_id=corpus_id)
    if log:
        _log.info("config layer=corpus corpus=%s keys=%d", corpus_id, len(values))
        log_ignored(layer.ignored, corpus_id)
    return layer


def log_ignored(items: Iterable[IgnoredKey], corpus_id: str) -> None:
    """One warning per ignored key: key, layer, reason and corpus, never a value (CFG-354)."""
    for item in items:
        _log.warning(
            "config key ignored key=%s layer=%s reason=%s corpus=%s",
            _short(item.key),
            item.layer,
            item.reason,
            corpus_id,
        )


def corpus_notices(layer: LoadedLayer, *, corpus_id: str) -> list[Notice]:
    """One `CFG_KEY_IGNORED` per ignored row, with the corpus named and no value (CFG-352).

    The once-per-session rule (CFG-355) is the caller's `NoticeLog`; the corpus is part of
    each notice's key, so one bad key in two corpora gives two notices.
    """
    return [
        make_notice(
            "CFG_KEY_IGNORED",
            corpus=corpus_id,
            key=_short(item.key),
            layer=item.layer,
            reason=item.reason,
            key_extra=f"{item.key}|{item.layer}",
        )
        for item in layer.ignored
    ]


def check_corpus_write(
    key: str,
    value_json: str,
    *,
    registry: KeyRegistry | None = None,
    effective: EffectiveView | None = None,
) -> tuple[str, str]:
    """Validate a write of one `corpus_settings` row; nothing is stored (CFG-120, CFG-121).

    Returns the canonical key (CFG-040) and the normalized JSON form of the value (CFG-042).
    Raises `RagError`: `COR_KEY_FIXED` for a fixed fact (COR-003, CFG-122);
    `CFG_KEY_NOT_WRITABLE` with `detail.owner` `model_assign` for the embedder assignment
    (CFG-037); `CFG_KEY_UNKNOWN`; `CFG_KEY_NOT_WRITABLE` for a key under a barred prefix
    (CFG-036) or without the corpus layer; `CFG_VALUE_INVALID` for text that is not JSON or a
    value that fails validation. The checks run in that order (CFG-251): the layer before the
    value, so a key the corpus layer may not hold is `CFG_KEY_NOT_WRITABLE` whatever its value.

    Owners' validators and cross-key rules (CFG-103) are checked on ``effective`` with this
    write applied over it: the corpus's effective values before the write, for example
    ``snapshot.with_corpus(current_layer)``. A caller with a snapshot passes it. Without one,
    the registry's defaults stand in, which can refuse a write the effective values allow
    and accept one they break; the load (`ConfigSnapshot.with_corpus`) then ignores it.
    """
    reg = registry or default_registry()
    canonical, segments = _parse(key)
    shown = _short(canonical)
    if canonical in FIXED_KEYS:
        raise make_error("COR_KEY_FIXED", key=shown)
    if canonical in META_KEYS:
        raise make_error(
            "CFG_KEY_NOT_WRITABLE", key=shown, detail={"reason": "owner", "owner": _META_OWNER}
        )
    spec = None if segments is None else reg.lookup(canonical)
    if segments is None or spec is None:
        raise make_error("CFG_KEY_UNKNOWN", key=shown, detail={"suggestions": reg.suggestions(key)})
    if _barred(segments):
        raise make_error(
            "CFG_KEY_NOT_WRITABLE", key=shown, detail={"reason": "layer", "layer": "corpus"}
        )
    if "corpus" not in spec.layers:  # CFG-251: the allowed layers before the value (step 5)
        raise make_error(
            "CFG_KEY_NOT_WRITABLE",
            key=shown,
            detail={
                "reason": "layer",
                "layer": "corpus",
                "allowed_layers": sorted(spec.layers - {"default"}),
            },
        )
    try:
        decoded = json.loads(value_json)
    except (ValueError, TypeError, RecursionError):
        raise make_error(
            "CFG_VALUE_INVALID", key=shown, detail={"expected": "a JSON value"}
        ) from None
    normalized = reg.validate(canonical, decoded, "corpus", view=effective)
    return canonical, _dump(normalized)


def affects_queries(key: str, *, registry: KeyRegistry | None = None) -> bool:
    """The registry's `Aq` flag of ``key`` (CFG-038). A key the registry does not know counts
    as affecting queries, because a wrong `y` costs one cache miss and a wrong `n` can serve a
    stale result (CFG-015); `corpus_uid`, a fact no write changes, does not."""
    reg = registry or default_registry()
    canonical, segments = _parse(key)
    if canonical == "corpus_uid":
        return False
    spec = reg.lookup(canonical) if segments is not None else None
    return True if spec is None else spec.aq
