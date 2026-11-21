"""Extracted text in SQLite, original reference counts and the placement check (spec 02).

* Extracted text is zlib-compressed at `data.text.compression_level` and held in
  `extracted_texts.text_z` (STO-075).
* An original's `ref_count` is computed, never stored (STO-072).
* `placement_mismatches` is the DAT-010 check that `check_corpus` (STO-281) runs.
"""

from __future__ import annotations

import random
import sqlite3
import zlib

__all__ = ["compress_text", "decompress_text", "placement_mismatches", "ref_count"]


def compress_text(text: str, level: int) -> bytes:
    """The UTF-8 bytes of `text` compressed with zlib at `level` (0 to 9)."""
    if not 0 <= level <= 9:
        raise ValueError("the compression level is between 0 and 9")
    return zlib.compress(text.encode("utf-8"), level)


def decompress_text(blob: bytes) -> str:
    """The text `compress_text` made `blob` from."""
    return zlib.decompress(blob).decode("utf-8")


def ref_count(conn: sqlite3.Connection, content_sha256: str) -> int:
    """Versions with `original_state = 'stored'` that use this content hash (STO-072)."""
    row = conn.execute(
        "SELECT COUNT(*) FROM source_versions"
        " WHERE content_sha256 = ? AND original_state = 'stored'",
        (content_sha256,),
    ).fetchone()
    return int(row[0])


def placement_mismatches(
    conn: sqlite3.Connection, *, sample_pct: int | None
) -> list[tuple[str, int]]:
    """Placements whose chunk text differs from `extracted_text[char_start:char_end]` (DAT-010).

    Returns (`source_version_id`, `ordinal`) pairs. `sample_pct` is the share of placements
    to check, from 0 to 100; `None` checks every placement. A version with a placement but no
    extracted text is a mismatch for each of its placements.
    """
    rows = conn.execute(
        "SELECT p.source_version_id, p.ordinal, p.char_start, p.char_end, c.text"
        " FROM chunk_placements AS p JOIN chunks AS c ON c.chunk_seq = p.chunk_seq"
        " ORDER BY p.source_version_id, p.ordinal"
    ).fetchall()
    if sample_pct is not None:
        share = max(0, min(100, sample_pct)) / 100
        rows = [row for row in rows if random.random() < share]
    mismatches: list[tuple[str, int]] = []
    current_id: str | None = None
    current_text: str | None = None
    for version_id, ordinal, start, end, chunk_text in rows:
        if version_id != current_id:
            current_id = version_id
            blob = conn.execute(
                "SELECT text_z FROM extracted_texts WHERE source_version_id = ?", (version_id,)
            ).fetchone()
            current_text = None if blob is None else decompress_text(blob[0])
        if current_text is None or current_text[start:end] != chunk_text or end > len(current_text):
            mismatches.append((version_id, int(ordinal)))
    return mismatches
