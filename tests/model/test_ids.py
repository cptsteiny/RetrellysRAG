"""Tests for identifiers, hashes and timestamps (M0 plan Task 6)."""

import hashlib
import inspect
import re
import uuid
from datetime import UTC, datetime, timedelta, timezone
from pathlib import Path

import pytest

from retrellysrag.model import ids, timefmt
from retrellysrag.model.ids import (
    ID_PATTERNS,
    artifact_id,
    canonical_json,
    chunk_id,
    conflict_id,
    entity_id,
    golden_id,
    item_id,
    new_id,
    sha256_hex,
    source_id,
    source_version_id,
    uuid7,
)

MASTER_SPEC = Path(__file__).resolve().parents[2] / "docs" / "specs" / "00-master-spec.md"

CORPUS_UID = "01930000-0000-7000-8000-000000000001"
TEXT_A = "a" * 64
TEXT_B = "b" * 64

# Golden values. Each was computed once from the D-101 formula by hand-building the JSON
# bytes and hashing them with hashlib, separately from ids.py. They are permanent:
# identifiers persist in exports, so a change of encoding must fail these tests.
GOLD_SOURCE = "src_651c5310b344afaa195d"
GOLD_SOURCE_VERSION = "sv_b894a1fda430e5d4b76c"
GOLD_CHUNK = "ch_6b253225dd1b5105aa11f4ae"
GOLD_CHUNK_OCC1 = "ch_27fb1fb190ea96e1ab715871"
GOLD_CHUNK_NO_HEADINGS = "ch_1a3749bd03fff4b0a08a1061"
GOLD_ARTIFACT = "ar_bcb4d9101411ca0a0eeb2859"
GOLD_ARTIFACT_KEYED = "ar_375228a28c7b6b4773900569"
GOLD_ENTITY = "en_973393382a9356d7599b"
GOLD_CONFLICT = "cf_201918108df3a00b8953"
GOLD_GOLDEN = "gq_e6d9968eceac1cffea7b"
GOLD_ITEM = "wi_a238046c43abdf0e8871"

HEADING_PATH = ["Guide", "Naïve 日本"]
SRC = "file:///docs/café.md"


def test_hashes_are_lowercase_sha256_hex__MST_060() -> None:
    digest = sha256_hex(b"abc")
    assert digest == "ba7816bf8f01cfea414140de5dae2223b00361a396177a9cb410ff61f20015ad"
    assert digest == hashlib.sha256(b"abc").hexdigest()
    assert re.fullmatch(r"[0-9a-f]{64}", digest)


def test_canonical_json_form__MST_061() -> None:
    assert canonical_json({"b": 1, "a": ["é", None]}) == '{"a":["é",null],"b":1}'


def test_content_ids_are_deterministic__MST_061() -> None:
    s = source_id(CORPUS_UID, SRC)
    assert s == source_id(CORPUS_UID, SRC) == GOLD_SOURCE
    sv = source_version_id(s, TEXT_A)
    assert sv == source_version_id(s, TEXT_A) == GOLD_SOURCE_VERSION
    c = chunk_id(s, TEXT_B, HEADING_PATH, "chunker-1", 0)
    assert c == chunk_id(s, TEXT_B, HEADING_PATH, "chunker-1", 0) == GOLD_CHUNK
    assert chunk_id(s, TEXT_B, HEADING_PATH, "chunker-1", 1) == GOLD_CHUNK_OCC1
    assert chunk_id(s, TEXT_B, [], "chunker-1", 0) == GOLD_CHUNK_NO_HEADINGS
    # A tuple heading path gives the same id as a list.
    assert chunk_id(s, TEXT_B, tuple(HEADING_PATH), "chunker-1", 0) == GOLD_CHUNK
    # Input identifiers are sorted first, so order does not matter.
    assert artifact_id("summary", [s, c], "gen-v1", None) == GOLD_ARTIFACT
    assert artifact_id("summary", [c, s], "gen-v1", None) == GOLD_ARTIFACT
    assert artifact_id("summary", iter([c, s]), "gen-v1", "item-ü") == GOLD_ARTIFACT_KEYED
    assert entity_id(CORPUS_UID, "zoë", "person") == GOLD_ENTITY
    assert conflict_id([TEXT_B, TEXT_A]) == GOLD_CONFLICT
    assert conflict_id([TEXT_A, TEXT_B]) == GOLD_CONFLICT
    assert golden_id(CORPUS_UID, "what is größe?") == GOLD_GOLDEN
    assert item_id("job_x", "summarize", [s, c]) == GOLD_ITEM
    assert item_id("job_x", "summarize", [c, s]) == GOLD_ITEM


def test_golden_matches_independent_hand_built_bytes__MST_061() -> None:
    # Re-derive one golden here from literal JSON text, not from canonical_json.
    raw = f'["source","{CORPUS_UID}","file:///docs/café.md"]'.encode()
    assert "src_" + hashlib.sha256(raw).hexdigest()[:20] == GOLD_SOURCE
    chunk_raw = (
        f'["chunk","{GOLD_SOURCE}","{TEXT_B}",["Guide","Naïve 日本"],"chunker-1",0]'.encode()
    )
    assert "ch_" + hashlib.sha256(chunk_raw).hexdigest()[:24] == GOLD_CHUNK


def test_kind_tag_separates_identifier_types__MST_061() -> None:
    # Same fields, different kind: never the same hash input.
    assert ids.derive("source", "x", "y", length=20) != ids.derive("golden", "x", "y", length=20)


def test_chunk_id_ignores_version_and_position__MST_062() -> None:
    params = set(inspect.signature(chunk_id).parameters)
    assert params == {"source_id", "text_sha256", "heading_path", "chunker_version", "occurrence"}
    base = chunk_id(GOLD_SOURCE, TEXT_B, ["A", "B"], "c1", 0)
    assert base == chunk_id(GOLD_SOURCE, TEXT_B, ["A", "B"], "c1", 0)
    assert base != chunk_id(GOLD_SOURCE, TEXT_B, ["A", "C"], "c1", 0)
    assert base != chunk_id(GOLD_SOURCE, TEXT_B, ["A", "B"], "c1", 1)
    assert base != chunk_id(GOLD_SOURCE, TEXT_B, ["A", "B"], "c2", 0)
    assert base != chunk_id(GOLD_SOURCE, TEXT_A, ["A", "B"], "c1", 0)


def _identifier_rows() -> list[tuple[str, str]]:
    """Rows (name, form) of the identifier table of master section 5."""
    text = MASTER_SPEC.read_text(encoding="utf-8")
    section = text.split("## 5. Identifiers", 1)[1].split("**Derivation encoding", 1)[0]
    rows = []
    for line in section.splitlines():
        m = re.match(r"\| `(\w+)` \| ([^|]+) \|", line)
        if m:
            rows.append((m.group(1), m.group(2).strip()))
    return rows


def _sample(name: str) -> str:
    src = source_id(CORPUS_UID, SRC)
    samples = {
        "corpus_id": lambda: "my-corpus-1",
        "corpus_uid": lambda: str(uuid7()),
        "source_id": lambda: src,
        "source_version_id": lambda: source_version_id(src, TEXT_A),
        "chunk_id": lambda: chunk_id(src, TEXT_A, ["h"], "c1", 0),
        "artifact_id": lambda: artifact_id("summary", [src], "g", None),
        "entity_id": lambda: entity_id(CORPUS_UID, "n", "t"),
        "job_id": lambda: new_id("job"),
        "query_id": lambda: new_id("q"),
        "conflict_id": lambda: conflict_id([TEXT_A]),
        "ruling_id": lambda: new_id("rl"),
        "golden_id": lambda: golden_id(CORPUS_UID, "q"),
        "run_id": lambda: new_id("ev"),
        "bakeoff_id": lambda: new_id("bk"),
        "session_id": lambda: new_id("ses"),
        "approval_id": lambda: new_id("ap"),
        "snapshot_id": lambda: new_id("sn"),
        "recommendation_id": lambda: new_id("rec"),
        "holder_id": lambda: new_id("wk"),
        "item_id": lambda: item_id("job_x", "r", [src]),
        "batch_id": lambda: new_id("wb"),
    }
    return samples[name]()


def test_identifier_forms_match_master__DAT_001() -> None:
    rows = _identifier_rows()
    names = [name for name, _ in rows]
    assert len(names) >= 20
    assert set(ID_PATTERNS) == set(names)
    for name, form in rows:
        pattern = ID_PATTERNS[name]
        sample = _sample(name)
        assert pattern.fullmatch(sample), (name, sample)
        hex_form = re.fullmatch(r"`(\w+_)` \+ (\d+) hex", form)
        uuid_form = re.fullmatch(r"`(\w+_)` \+ UUIDv7", form)
        if hex_form:
            prefix, count = hex_form.group(1), int(hex_form.group(2))
            assert sample.startswith(prefix)
            assert re.fullmatch(rf"{prefix}[0-9a-f]{{{count}}}", sample)
            assert not pattern.fullmatch(sample + "0")
            assert not pattern.fullmatch(sample[:-1])
            assert not pattern.fullmatch(sample.upper())
        elif uuid_form:
            prefix = uuid_form.group(1)
            assert sample.startswith(prefix)
            assert uuid.UUID(sample[len(prefix) :]).version == 7
            assert not pattern.fullmatch(sample[len(prefix) :])
        elif form == "UUIDv7":
            assert uuid.UUID(sample).version == 7
        else:
            assert form.startswith("slug"), (name, form)
            assert pattern.fullmatch("a")
            assert pattern.fullmatch("a" + "b" * 47)
            assert not pattern.fullmatch("a" + "b" * 48)
            assert not pattern.fullmatch("-a")
            assert not pattern.fullmatch("A")


def test_new_id_form__DAT_001() -> None:
    value = new_id("job")
    assert value.startswith("job_")
    assert uuid.UUID(value[4:]).version == 7


def test_timestamps_utc_iso8601__DAT_004() -> None:
    now = timefmt.utc_now()
    assert re.fullmatch(r"\d{4}-\d\d-\d\dT\d\d:\d\d:\d\d\.\d{3}Z", now)
    assert timefmt.parse_utc_text(now).tzinfo is not None

    plus_two = timezone(timedelta(hours=2))
    local = datetime(2026, 11, 20, 14, 30, 5, 123456, tzinfo=plus_two)
    text = timefmt.to_utc_text(local)
    assert text == "2026-11-20T12:30:05.123Z"
    parsed = timefmt.parse_utc_text(text)
    assert parsed == datetime(2026, 11, 20, 12, 30, 5, 123000, tzinfo=UTC)
    assert timefmt.to_utc_text(parsed) == text
    assert timefmt.to_utc_text(datetime(2026, 1, 2, 3, 4, 5, tzinfo=UTC)) == (
        "2026-01-02T03:04:05.000Z"
    )


def test_timestamps_reject_bad_forms__DAT_004() -> None:
    with pytest.raises(ValueError):
        timefmt.to_utc_text(datetime(2026, 11, 20, 12, 0, 0))  # naive
    for bad in (
        "2026-11-20T12:30:05Z",
        "2026-11-20T12:30:05.123+00:00",
        "2026-11-20 12:30:05.123Z",
        "2026-11-20T12:30:05.1234Z",
        "",
    ):
        with pytest.raises(ValueError):
            timefmt.parse_utc_text(bad)


def test_uuid7_version_and_order__MST_061(monkeypatch: pytest.MonkeyPatch) -> None:
    # The generator's state is process-wide: a run at a far-future millisecond moves it to the
    # year 2096, and every later `uuid7()` of the same pytest worker would stay there (ledger ids
    # of another process sort before them, `ingest/test_propagate.py` DAT-077). The run is inside
    # a context that saves the state and puts it back, and the check that it was put back is in
    # this test too, so it holds whichever worker runs the test and in whatever order.
    base_ms = (
        4_000_000_000_000  # far ahead of the real clock, so earlier calls cannot have passed it
    )
    with monkeypatch.context() as scope:
        scope.setattr(ids, "_last_ms", ids._last_ms)
        scope.setattr(ids, "_last_rand", ids._last_rand)
        values = [uuid7(base_ms) for _ in range(10_000)]
        assert all(v.version == 7 and v.variant == uuid.RFC_4122 for v in values)
        assert all(a < b for a, b in zip(values, values[1:], strict=False))
        assert len(set(values)) == 10_000
        # The timestamp field is the first 48 bits, milliseconds since the epoch.
        assert values[0].int >> 80 == base_ms
        # A clock that steps back does not break the order.
        assert uuid7(base_ms - 1_000) > values[-1]
        # Real clock calls are strictly increasing too.
        real = [uuid7() for _ in range(2_000)]
        assert all(a < b for a, b in zip(real, real[1:], strict=False))
    # Left as found: an id made now is not in the year 2096.
    assert uuid7().int >> 80 < base_ms
