"""Tiers: the T0 to T5 index builders and retrievers (spec 04).

M1 holds the indexing entry point that ingestion calls inside its document transaction
(spec 04 section 2.5, TIR-025 to TIR-029).
"""

from __future__ import annotations

from retrellysrag.tiers.indexing import (
    AddedChunk,
    IndexDelta,
    IndexingContext,
    build_index_text,
    index_changes,
    index_text_sha256,
)

__all__ = [
    "AddedChunk",
    "IndexDelta",
    "IndexingContext",
    "build_index_text",
    "index_changes",
    "index_text_sha256",
]
