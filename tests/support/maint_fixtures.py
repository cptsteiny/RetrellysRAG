"""Shared pieces of the maintenance, copy and contract tests (M0 plan Task 20)."""

from __future__ import annotations

import hashlib
import os
import time
from pathlib import Path

from retrellysrag.config.service import ConfigService
from retrellysrag.model.ids import source_id, source_version_id
from retrellysrag.model.records import CorpusRecord
from retrellysrag.storage.corpus import SqliteCorpusStore, WriteTxn
from retrellysrag.storage.registry import SqliteRegistry
from retrellysrag.storage.texts import compress_text
from tests.support.store_fixtures import make_corpus, make_registry

NOW = "2026-11-20T10:00:00.000Z"
TEXT = "alpha beta gamma delta"


class Token:
    """A lease token the tests' accepting verifier lets through."""

    def __init__(self, corpus_uid: str = "uid", holder_id: str = "holder", generation: int = 1):
        self.corpus_uid = corpus_uid
        self.holder_id = holder_id
        self.generation = generation


def make_env(
    data_home: Path, corpus_id: str = "alpha"
) -> tuple[SqliteRegistry, ConfigService, CorpusRecord, SqliteCorpusStore]:
    """A registry, one corpus and its write store on `data_home`; the databases are copies of
    the templates (I1 plan choice 6), so no migration script runs."""
    registry, cfg = make_registry(data_home)
    record = make_corpus(registry, corpus_id)
    return registry, cfg, record, SqliteCorpusStore.open(record, "write", cfg)


def age(path: Path, hours: float) -> Path:
    """Set the modification time of `path` to `hours` ago."""
    stamp = time.time() - hours * 3600
    os.utime(path, (stamp, stamp))
    return path


def write_file(path: Path, size: int = 10, *, hours_old: float = 0) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(b"x" * size)
    return age(path, hours_old) if hours_old else path


def seed_document(
    store: SqliteCorpusStore, uid: str, uri: str = "file:a", text: str = TEXT, *, chunks: int = 2
) -> tuple[str, str]:
    """A source, one version with extracted text and `chunks` chunks whose placements match the
    text. Returns (source_id, source_version_id). Bypasses the lease (a plain write)."""
    sid = source_id(uid, uri)
    digest = hashlib.sha256(uri.encode()).hexdigest()
    svid = source_version_id(sid, digest)
    words = text.split(" ")
    with store.write(name="seed") as txn:
        txn.execute(
            "INSERT INTO sources (source_id, canonical_uri, uri_kind, status, first_seen_at)"
            " VALUES (?, ?, 'file', 'active', ?)",
            (sid, uri, NOW),
        )
        txn.execute(
            "INSERT INTO source_versions (source_version_id, source_id, content_sha256,"
            " size_bytes, status, ingest_state, ingested_at, original_state)"
            " VALUES (?, ?, ?, 1, 'current', 'recorded', ?, 'not_stored')",
            (svid, sid, digest, NOW),
        )
        txn.execute(
            "INSERT INTO extracted_texts (source_version_id, text_z, compression, text_sha256,"
            " char_count, line_count) VALUES (?, ?, 'zlib', ?, ?, 1)",
            (svid, compress_text(text, 6), digest, len(text)),
        )
        position = 0
        for ordinal in range(chunks):
            piece = words[ordinal]
            start = text.index(piece, position)
            end = start + len(piece)
            position = end
            _add_chunk(txn, sid, svid, ordinal, piece, start, end)
        store.bump_epoch(txn, "ingest")
    return sid, svid


def _add_chunk(
    txn: WriteTxn, sid: str, svid: str, ordinal: int, piece: str, start: int, end: int
) -> None:
    txn.execute(
        "INSERT INTO chunks (chunk_id, source_id, text, text_sha256, heading_path, occurrence,"
        " block_type, chunker_name, chunker_version) VALUES (?, ?, ?, ?, '[]', ?, 'paragraph',"
        " 'fixture', '1')",
        (f"ch_{svid[3:11]}{ordinal:016d}", sid, piece, f"{ordinal:064x}", ordinal),
    )
    txn.execute(
        "INSERT INTO chunk_placements (source_version_id, ordinal, chunk_seq, char_start,"
        " char_end, line_start, line_end) SELECT ?, ?, chunk_seq, ?, ?, 1, 1 FROM chunks"
        " WHERE chunk_id = ?",
        (svid, ordinal, start, end, f"ch_{svid[3:11]}{ordinal:016d}"),
    )


def table_counts(store: SqliteCorpusStore) -> dict[str, int]:
    """Row counts of every table of `corpus.db`."""
    with store.read() as txn:
        names = [
            r[0]
            for r in txn.query(
                "SELECT name FROM sqlite_master WHERE type = 'table' AND name NOT LIKE 'sqlite_%'"
                " ORDER BY name"
            )
        ]
        return {n: int(txn.query(f'SELECT count(*) FROM "{n}"')[0][0]) for n in names}
