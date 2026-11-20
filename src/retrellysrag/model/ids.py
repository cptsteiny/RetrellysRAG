"""Identifiers, content hashes and the identifier patterns of master spec section 5.

Derived identifiers follow D-101: the prefix plus the first 20 or 24 lowercase hex
characters of SHA-256 over the UTF-8 bytes of the compact JSON array
``[kind, field1, field2, ...]``. The encoding is permanent: identifiers persist in
exports and in every corpus database.
"""

from __future__ import annotations

import hashlib
import json
import re
import secrets
import threading
import time
import uuid
from collections.abc import Iterable, Mapping, Sequence
from types import MappingProxyType
from typing import Literal

__all__ = [
    "ID_PATTERNS",
    "artifact_id",
    "canonical_json",
    "chunk_id",
    "conflict_id",
    "derive",
    "entity_id",
    "golden_id",
    "item_id",
    "new_id",
    "sha256_hex",
    "source_id",
    "source_version_id",
    "uuid7",
]

IdPrefix = Literal["job", "q", "rl", "ev", "bk", "ses", "ap", "sn", "rec", "wk", "wb"]


def sha256_hex(data: bytes) -> str:
    """SHA-256 of ``data`` as 64 lowercase hex characters (MST-060)."""
    return hashlib.sha256(data).hexdigest()


def canonical_json(value: object) -> str:
    """Compact JSON with sorted keys and non-ASCII characters written as themselves."""
    return json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(",", ":"))


def derive(kind: str, *parts: object, length: int) -> str:
    """First ``length`` hex characters of SHA-256 over ``canonical_json([kind, *parts])``."""
    digest = sha256_hex(canonical_json([kind, *parts]).encode("utf-8"))
    return digest[:length]


def source_id(corpus_uid: str, canonical_uri: str) -> str:
    return "src_" + derive("source", corpus_uid, canonical_uri, length=20)


def source_version_id(source_id: str, content_sha256: str) -> str:
    return "sv_" + derive("source_version", source_id, content_sha256, length=20)


def chunk_id(
    source_id: str,
    text_sha256: str,
    heading_path: Sequence[str],
    chunker_version: str,
    occurrence: int,
) -> str:
    """Chunk identifier. Takes no source version and no position (MST-062)."""
    return "ch_" + derive(
        "chunk",
        source_id,
        text_sha256,
        list(heading_path),
        chunker_version,
        occurrence,
        length=24,
    )


def artifact_id(
    kind: str,
    input_ids: Iterable[str],
    generator_fingerprint: str,
    item_key: str | None,
) -> str:
    return "ar_" + derive(
        "artifact",
        kind,
        sorted(input_ids),
        generator_fingerprint,
        item_key,
        length=24,
    )


def entity_id(corpus_uid: str, normalized_name: str, entity_type: str) -> str:
    return "en_" + derive("entity", corpus_uid, normalized_name, entity_type, length=20)


def conflict_id(text_sha256s: Iterable[str]) -> str:
    return "cf_" + derive("conflict", sorted(text_sha256s), length=20)


def golden_id(corpus_uid: str, normalized_query: str) -> str:
    return "gq_" + derive("golden", corpus_uid, normalized_query, length=20)


def item_id(job_id: str, role: str, input_ids: Iterable[str]) -> str:
    return "wi_" + derive("work_item", job_id, role, sorted(input_ids), length=20)


# UUIDv7 (RFC 9562 section 5.7): 48-bit millisecond timestamp, 4-bit version, 12 random
# bits, 2-bit variant, 62 random bits. Monotonic within a process by the method of
# section 6.2 (fixed-length random counter): when the clock does not advance, the 74
# random bits of the previous value are incremented.
_RAND_BITS = 74
_state_lock = threading.Lock()
_last_ms = -1
_last_rand = 0


def uuid7(now_ms: int | None = None) -> uuid.UUID:
    """A version 7 UUID, strictly increasing within this process."""
    global _last_ms, _last_rand
    ms = time.time_ns() // 1_000_000 if now_ms is None else now_ms
    with _state_lock:
        if ms > _last_ms:
            _last_ms = ms
            # Leave the top bit clear so there is room to count within a millisecond.
            _last_rand = secrets.randbits(_RAND_BITS - 1)
        else:
            _last_rand += 1 + secrets.randbits(16)
            if _last_rand >> _RAND_BITS:
                _last_ms += 1
                _last_rand = secrets.randbits(_RAND_BITS - 1)
        ms, rand = _last_ms, _last_rand
    rand_a = rand >> 62
    rand_b = rand & ((1 << 62) - 1)
    value = (ms << 80) | (0x7 << 76) | (rand_a << 64) | (0b10 << 62) | rand_b
    return uuid.UUID(int=value)


def new_id(prefix: IdPrefix) -> str:
    """A time-ordered identifier ``<prefix>_<uuid7>`` (master section 5)."""
    return f"{prefix}_{uuid7()}"


_UUID7 = r"[0-9a-f]{8}-[0-9a-f]{4}-7[0-9a-f]{3}-[89ab][0-9a-f]{3}-[0-9a-f]{12}"


def _hex(prefix: str, count: int) -> re.Pattern[str]:
    return re.compile(rf"{prefix}_[0-9a-f]{{{count}}}")


def _prefixed_uuid(prefix: str) -> re.Pattern[str]:
    return re.compile(rf"{prefix}_{_UUID7}")


# One pattern per identifier of master section 5, matched with ``fullmatch``.
ID_PATTERNS: Mapping[str, re.Pattern[str]] = MappingProxyType(
    {
        "corpus_id": re.compile(r"[a-z0-9][a-z0-9-]{0,47}"),
        "corpus_uid": re.compile(_UUID7),
        "source_id": _hex("src", 20),
        "source_version_id": _hex("sv", 20),
        "chunk_id": _hex("ch", 24),
        "artifact_id": _hex("ar", 24),
        "entity_id": _hex("en", 20),
        "job_id": _prefixed_uuid("job"),
        "query_id": _prefixed_uuid("q"),
        "conflict_id": _hex("cf", 20),
        "ruling_id": _prefixed_uuid("rl"),
        "golden_id": _hex("gq", 20),
        "run_id": _prefixed_uuid("ev"),
        "bakeoff_id": _prefixed_uuid("bk"),
        "session_id": _prefixed_uuid("ses"),
        "approval_id": _prefixed_uuid("ap"),
        "snapshot_id": _prefixed_uuid("sn"),
        "recommendation_id": _prefixed_uuid("rec"),
        "holder_id": _prefixed_uuid("wk"),
        "item_id": _hex("wi", 20),
        "batch_id": _prefixed_uuid("wb"),
    }
)
