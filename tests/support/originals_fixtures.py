"""Shared pieces of the originals store tests (M0 plan Task 15)."""

from __future__ import annotations

from retrellysrag.model.ids import source_id, source_version_id
from retrellysrag.storage.corpus import WriteTxn

NOW = "2026-11-20T10:00:00.000Z"


def add_version(
    txn: WriteTxn, corpus_uid: str, uri: str, content_sha256: str, size: int = 1
) -> tuple[str, str]:
    """A source and one `not_stored` version of it; returns (source_id, source_version_id)."""
    sid = source_id(corpus_uid, uri)
    svid = source_version_id(sid, content_sha256)
    txn.execute(
        "INSERT INTO sources (source_id, canonical_uri, uri_kind, status, first_seen_at)"
        " VALUES (?, ?, 'file', 'active', ?)",
        (sid, uri, NOW),
    )
    txn.execute(
        "INSERT INTO source_versions (source_version_id, source_id, content_sha256, size_bytes,"
        " status, ingest_state, ingested_at, original_state)"
        " VALUES (?, ?, ?, ?, 'current', 'acquired', ?, 'not_stored')",
        (svid, sid, content_sha256, size, NOW),
    )
    return sid, svid


def add_text_chunk_origin(txn: WriteTxn, sid: str, svid: str, content_sha256: str) -> None:
    """Rows a purge must never touch: extracted text, a chunk with a placement, an origin."""
    txn.execute(
        "INSERT INTO extracted_texts (source_version_id, text_z, compression, text_sha256,"
        " char_count, line_count) VALUES (?, ?, 'zlib', ?, 1, 1)",
        (svid, b"x", content_sha256),
    )
    txn.execute(
        "INSERT INTO chunks (chunk_id, source_id, text, text_sha256, heading_path, occurrence,"
        " block_type, chunker_name, chunker_version) VALUES (?, ?, 'x', ?, '[]', 0, 'paragraph',"
        " 'fixture', '1')",
        ("ch_" + svid[3:].ljust(24, "0"), sid, content_sha256),
    )
    txn.execute(
        "INSERT INTO chunk_placements (source_version_id, ordinal, chunk_seq, char_start,"
        " char_end, line_start, line_end) SELECT ?, 0, chunk_seq, 0, 1, 1, 1 FROM chunks"
        " WHERE source_id = ?",
        (svid, sid),
    )
    txn.execute(
        "INSERT INTO origin_records (origin_id, source_id, source_version_id, acquired_at,"
        " acquired_on_host) VALUES (?, ?, ?, ?, 'host')",
        ("or_" + svid[3:], sid, svid, NOW),
    )
