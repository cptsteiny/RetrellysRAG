"""Fixture builders for the document commit and propagation tests (M1 P1 Task 20).

No test functions live here. The builders make records the way ingestion will (spec 01 section
2, master section 5): identifiers from `model.ids`, offsets in code points, 1-based lines, and
artifact ids and fingerprints that `ArtifactRepo.create` accepts.

The module is also a child process for the expiry crash test (DAT-077):

    python -m tests.support.records expire <data_home> <uid> <source_id> <now> <versions> <days>

It commits one `expire_versions` pass, prints `committed <releasable ids as JSON>` and then
blocks on standard input, so the test can kill it between the commit and the release.

And a worker for the history job's crash test (DAT-074, review R9-F8):

    python -m tests.support.records history <data_home>

It runs the worker loop with the `history_unsearchable` handler, whose apply changes nothing
(so the unit stays listed), prints `committed <unit key>` after the first unit's checkpoint
commits and then blocks on standard input, holding the job, until the test kills it.
"""

from __future__ import annotations

import dataclasses
import json
import random
import sys
from array import array
from collections.abc import Iterator, Mapping, Sequence
from contextlib import contextmanager
from pathlib import Path
from types import MappingProxyType

from retrellysrag.config.registry import default_registry
from retrellysrag.config.service import ConfigService
from retrellysrag.ingest import (
    CommitContext,
    PropagationReport,
    commit_version,
    expire_versions,
    remove_source,
    reprocess_version,
)
from retrellysrag.model.data import (
    ArtifactKind,
    Chunk,
    ChunkPlacement,
    ChunkRegion,
    DateCandidate,
    DerivationLink,
    DerivedArtifact,
    DocumentCommit,
    ExtractedText,
    Generator,
    InputKind,
    LinkRole,
    OriginRecord,
    SecretFinding,
    Source,
    SourceVersion,
    TableCell,
    TableRecord,
)
from retrellysrag.model.ids import artifact_id as derive_artifact_id
from retrellysrag.model.ids import chunk_id as derive_chunk_id
from retrellysrag.model.ids import sha256_hex, source_id, source_version_id, uuid7
from retrellysrag.model.notices import NoticeLog
from retrellysrag.storage import SqliteKeywordIndex, SqliteVectorIndex, VectorRow
from retrellysrag.storage.artifacts import ArtifactRepo, input_fingerprint
from retrellysrag.storage.chunks import ChunkRepo, line_count_of
from retrellysrag.storage.corpus import SqliteCorpusStore
from retrellysrag.tiers import IndexDelta, IndexingContext, build_index_text, index_text_sha256
from retrellysrag.tiers.indexing import artifact_index_text

NOW = "2026-11-20T10:00:00.000Z"
DIM = 8
FINGERPRINT = "0123456789abcdef"
FINGERPRINT_JSON = '{"model": "fixture-embedder", "dim": 8}'
GENERATOR = Generator(
    generator_kind="algorithm",
    provider=None,
    model=None,
    model_version=None,
    prompt_sha256=None,
    parameters=MappingProxyType({}),
    code_version="fixture-1",
    generator_fingerprint=sha256_hex(b"fixture generator 1"),
)
TABLE_ID = "t0"

# A block: (heading path, text) or (heading path, text, index header).
Block = tuple[Sequence[str], str] | tuple[Sequence[str], str, str | None]


# --- documents ---------------------------------------------------------------------------------


def doc(
    corpus_uid: str,
    uri: str,
    blocks: Sequence[Block],
    *,
    content: bytes | None = None,
    ingested_at: str = NOW,
    tables: Sequence[int] = (),
    table_summary: str | None = None,
    parser_version: str = "1",
    chunker_version: str = "1",
    separator: str = "\n\n",
    secrets: Sequence[tuple[int, int]] = (),
    regions: bool = False,
    title: str = "Fixture title",
) -> DocumentCommit:
    """One document as ingestion would commit it.

    The extracted text is the block texts joined by `separator`; each block is one chunk.
    `tables` names the blocks that are the row-group chunks of one table (`t0`, one column, one
    cell per row); `table_summary` adds a `table_summary` artifact with a `support` link to each
    of them. `secrets` are (start, end) spans of secret findings; `regions` gives each placement
    one box. The version is `not_stored`: a stored original is reached only through
    `OriginalsStore.record` (STO-061)."""
    sid = source_id(corpus_uid, uri)
    parts = [_block(b) for b in blocks]
    text = separator.join(t for _, t, _ in parts)
    raw = text.encode("utf-8") if content is None else content
    content_sha = sha256_hex(raw)
    svid = source_version_id(sid, content_sha)
    text_sha = sha256_hex(text.encode("utf-8"))

    chunks: list[Chunk] = []
    seen: dict[tuple[tuple[str, ...], str], int] = {}
    starts: list[int] = []
    position = 0
    for index, (heading, body, header) in enumerate(parts):
        key = (heading, body)
        occurrence = seen.get(key, 0)
        seen[key] = occurrence + 1
        body_sha = sha256_hex(body.encode("utf-8"))
        chunks.append(
            Chunk(
                chunk_id=derive_chunk_id(sid, body_sha, heading, chunker_version, occurrence),
                source_id=sid,
                text=body,
                text_sha256=body_sha,
                heading_path=heading,
                occurrence=occurrence,
                block_type="table" if index in tables else "paragraph",
                index_header=header,
                chunker_name="fixture",
                chunker_version=chunker_version,
                token_count=len(body.split()),
            )
        )
        starts.append(position)
        position += len(body) + len(separator)

    first_of_heading: dict[tuple[str, ...], str] = {}
    placements: list[ChunkPlacement] = []
    region_rows: list[ChunkRegion] = []
    for index, chunk in enumerate(chunks):
        start = starts[index]
        end = start + len(chunk.text)
        line_start = text[:start].count("\n") + 1
        parent = first_of_heading.setdefault(chunk.heading_path, chunk.chunk_id)
        placements.append(
            ChunkPlacement(
                chunk_id=chunk.chunk_id,
                source_version_id=svid,
                ordinal=index,
                char_start=start,
                char_end=end,
                line_start=line_start,
                line_end=line_start + chunk.text.count("\n"),
                page_start=None,
                page_end=None,
                page_label=None,
                table_id=TABLE_ID if index in tables else None,
                figure_id=None,
                cell_range=None,
                symbol_path=None,
                byte_start=None,
                byte_end=None,
                native=None,
                parent_chunk_id=None if parent == chunk.chunk_id else parent,
                prev_chunk_id=chunks[index - 1].chunk_id if index > 0 else None,
                next_chunk_id=chunks[index + 1].chunk_id if index + 1 < len(chunks) else None,
            )
        )
        if regions:
            region_rows.append(
                ChunkRegion(
                    chunk_id=chunk.chunk_id,
                    source_version_id=svid,
                    region_no=0,
                    page=1,
                    x0=0.0,
                    y0=0.0,
                    x1=10.0,
                    y1=10.0,
                    coord_origin="top-left",
                    unit="pt",
                    page_width=612.0,
                    page_height=792.0,
                    char_start=start,
                    char_end=end,
                    ordinal=index,
                )
            )

    table_rows: tuple[TableRecord, ...] = ()
    cells: tuple[TableCell, ...] = ()
    artifacts: tuple[tuple[DerivedArtifact, tuple[DerivationLink, ...]], ...] = ()
    if tables:
        table_rows = (
            TableRecord(
                svid, TABLE_ID, len(tables), 1, None, None, None, None, None, None, None, None
            ),
        )
        cells = tuple(
            TableCell(
                svid, TABLE_ID, row, 0, 1, 1, chunks[i].text, "none", None, None, None, None, None
            )
            for row, i in enumerate(tables)
        )
    if table_summary is not None:
        if not tables:
            raise ValueError("a table summary needs table blocks")
        artifacts = (
            artifact(
                "table_summary",
                [("chunk", chunks[i].chunk_id, chunks[i].text_sha256) for i in tables],
                roles=["support"] * len(tables),
                text=table_summary,
            ),
        )

    findings = tuple(
        SecretFinding(
            source_version_id=svid,
            rule_id="rule.fixture",
            rules_version="1",
            char_start=s,
            char_end=e,
            line_start=text[:s].count("\n") + 1,
            line_end=text[:e].count("\n") + 1,
        )
        for s, e in secrets
    )
    fingerprint = f"parser=fixture/{parser_version};chunker=fixture/{chunker_version}"
    return DocumentCommit(
        source=Source(
            source_id=sid,
            corpus_uid=corpus_uid,
            canonical_uri=uri,
            uri_kind="file",
            title=title,
            mimetype="text/plain",
            authority_class=None,
            tags=(),
            status="active",
            current_version_id=svid,
            first_seen_at=ingested_at,
        ),
        version=SourceVersion(
            source_version_id=svid,
            source_id=sid,
            content_sha256=content_sha,
            size_bytes=len(raw),
            source_modified_at=None,
            source_mtime_ns=None,
            status="current",
            ingested_at=ingested_at,
            superseded_at=None,
            removed_at=None,
            expired_at=None,
            replaced_by=None,
            parser_name="fixture",
            parser_version=parser_version,
            extracted_text_sha256=text_sha,
            processing_fingerprint=fingerprint,
            parse_status="ok",
            doc_properties=None,
            scope_hints=None,
            page_count=None,
            language=None,
            original_state="not_stored",
            original_has_secret=bool(findings),
            secret_scan_mode="report" if findings else "off",
            secret_rules_version="1",
            searchable=True,
            ingest_state="recorded",
        ),
        text=ExtractedText(svid, text, text_sha, len(text), line_count_of(text)),
        chunks=tuple(chunks),
        placements=tuple(placements),
        regions=tuple(region_rows),
        tables=table_rows,
        cells=cells,
        secret_findings=findings,
        date_candidates=(
            DateCandidate(
                candidate_id=f"dc_{uuid7().hex}",
                source_version_id=svid,
                kind="fs_mtime",
                value=ingested_at,
                precision="datetime",
                found_in="filesystem",
                raw_text=None,
                char_start=None,
                char_end=None,
                confidence=0.5,
                extractor=f"fixture/{parser_version}",
            ),
        ),
        origin=OriginRecord(f"or_{uuid7().hex}", sid, svid, ingested_at, "host", *([None] * 21)),
        artifacts=artifacts,
    )


def _block(block: Block) -> tuple[tuple[str, ...], str, str | None]:
    if len(block) == 2:
        heading, body = block  # type: ignore[misc]
        return tuple(heading), body, None
    heading, body, header = block  # type: ignore[misc]
    return tuple(heading), body, header


def artifact(
    kind: ArtifactKind,
    inputs: Sequence[tuple[InputKind, str, str]],
    *,
    roles: Sequence[LinkRole],
    text: str,
    generator: Generator = GENERATOR,
    generated_at: str = NOW,
    item_key: str | None = None,
) -> tuple[DerivedArtifact, tuple[DerivationLink, ...]]:
    """An artifact over `inputs` ((kind, id, hash) each, with one role each), with the id of
    master section 5 and the `input_fingerprint` of D-109."""
    if len(inputs) != len(roles):
        raise ValueError("one role per input")
    aid = derive_artifact_id(
        kind, {i for _, i, _ in inputs}, generator.generator_fingerprint, item_key
    )
    links = tuple(
        DerivationLink(aid, input_kind, input_id, input_hash, role, None, None)
        for (input_kind, input_id, input_hash), role in zip(inputs, roles, strict=True)
    )
    return (
        DerivedArtifact(
            artifact_id=aid,
            corpus_uid="",  # not stored; a read fills it from corpus_meta
            kind=kind,
            text=text,
            text_sha256=sha256_hex(text.encode("utf-8")),
            generator=generator,
            input_fingerprint=input_fingerprint(links, generator.generator_fingerprint),
            status="valid",
            generated_at=generated_at,
            invalidated_at=None,
            invalid_reason=None,
        ),
        links,
    )


def chunk_input(d: DocumentCommit, index: int) -> tuple[InputKind, str, str]:
    """The (kind, id, hash) input of block `index` of `d`."""
    chunk = d.chunks[index]
    return ("chunk", chunk.chunk_id, chunk.text_sha256)


# --- vectors and the commit context -----------------------------------------------------------


def vector(seed: int, dim: int = DIM) -> bytes:
    """A deterministic L2-normalized vector as little-endian float32 bytes."""
    rng = random.Random(seed)
    values = [rng.uniform(-1.0, 1.0) for _ in range(dim)]
    norm = sum(v * v for v in values) ** 0.5
    packed = array("f", [v / norm for v in values])
    if sys.byteorder == "big":
        packed.byteswap()
    return packed.tobytes()


def default_cfg(store: SqliteCorpusStore) -> ConfigService:
    """Default configuration (no user file is read or written)."""
    return ConfigService(store.record.path / "no-such-config.toml", default_registry(), NoticeLog())


def commit_ctx(
    store: SqliteCorpusStore,
    *,
    lexical: bool = True,
    dense: bool = True,
    fingerprint: str = FINGERPRINT,
    history: bool = False,
    retention_versions: int = 3,
    retention_days: int = 365,
    eager: frozenset[str] = frozenset(),
    now: str = NOW,
    cfg: ConfigService | None = None,
) -> CommitContext:
    """A context over the real `SqliteKeywordIndex` and `SqliteVectorIndex`, with the space of
    `fingerprint` ensured (its own write, epoch reason `space`, when it creates it)."""
    vectors = SqliteVectorIndex(store, cfg or default_cfg(store), store.record.path)
    with store.write(name="test.space") as txn:
        created: list[str] = []
        vectors.ensure_space(txn, fingerprint, DIM, FINGERPRINT_JSON, created=created)
        if created:
            store.bump_epoch(txn, "space")
    return CommitContext(
        store=store,
        indexing=IndexingContext(
            keyword=SqliteKeywordIndex(),
            vectors=vectors,
            lexical=lexical,
            dense=dense,
            embed_fingerprint=fingerprint,
            eager=eager,
        ),
        history_searchable=history,
        retention_versions=retention_versions,
        retention_days=retention_days,
        now=now,
    )


def with_now(ctx: CommitContext, now: str, **changes: object) -> CommitContext:
    return dataclasses.replace(ctx, now=now, **changes)  # type: ignore[arg-type]


def index_text_of(store: SqliteCorpusStore, index_id: int) -> str:
    """The index text the embed job would embed for `index_id` (TIR-027, TIR-029)."""
    with store.read() as txn:
        return _index_text(txn, index_id)


def _index_text(txn, index_id: int) -> str:  # type: ignore[no-untyped-def]
    artifacts = ArtifactRepo(txn)
    chunks = ChunkRepo(txn)
    kind, ident = artifacts.resolve_index_id(index_id)
    if kind == "artifact":
        found = artifacts.get(ident)
        assert found is not None and found.text is not None
        grounding = artifacts.grounding_chunk(ident)
        heading = () if grounding is None else chunks.get_chunk(grounding).heading_path  # type: ignore[union-attr]
        return artifact_index_text(heading, found.text)
    chunk = chunks.get_chunk(ident)
    assert chunk is not None
    prefix = artifacts.valid_context_prefix(ident)
    return build_index_text(chunk.heading_path, chunk.index_header, prefix, chunk.text)


def embed_all(store: SqliteCorpusStore, ctx: CommitContext, delta: IndexDelta) -> None:
    """Write a vector for each id of `delta.wanting_vector` through `VectorIndex.add`, as the
    embed job would (epoch reason `embeddings`)."""
    if not delta.wanting_vector:
        return
    fp = ctx.indexing.embed_fingerprint
    assert fp is not None
    with store.write(name="test.embed") as txn:
        rows = [
            VectorRow(i, vector(i % 100_000), index_text_sha256(_index_text(txn, i)), False)
            for i in delta.wanting_vector
        ]
        ctx.indexing.vectors.add(txn, fp, rows)
        store.bump_epoch(txn, "embeddings")


# --- running an operation in its own transaction ------------------------------------------------


@contextmanager
def tx(store: SqliteCorpusStore, name: str = "test.propagate") -> Iterator[object]:
    with store.write(name=name, exempt="propagation") as txn:
        yield txn


def run_commit(
    store: SqliteCorpusStore, ctx: CommitContext, d: DocumentCommit
) -> PropagationReport:
    with store.write(name="test.commit", exempt="document") as txn:
        return commit_version(txn, ctx, d)


def run_remove(
    store: SqliteCorpusStore, ctx: CommitContext, sid: str, *, by_user: bool = True
) -> PropagationReport:
    with store.write(name="test.remove", exempt="propagation") as txn:
        return remove_source(txn, ctx, sid, by_user=by_user)


def run_expire(
    store: SqliteCorpusStore, ctx: CommitContext, sid: str, *, now: str
) -> list[PropagationReport]:
    with store.write(name="test.expire", exempt="propagation") as txn:
        return expire_versions(txn, ctx, sid, now=now)


def run_reprocess(
    store: SqliteCorpusStore, ctx: CommitContext, d: DocumentCommit
) -> PropagationReport:
    with store.write(name="test.reprocess", exempt="propagation") as txn:
        return reprocess_version(txn, ctx, d)


def seqs_of(store: SqliteCorpusStore, chunk_ids: Sequence[str]) -> Mapping[str, int]:
    with store.read() as txn:
        return ChunkRepo(txn).chunk_seqs(chunk_ids)


def artifact_index_id(store: SqliteCorpusStore, artifact_id: str) -> int:
    with store.read() as txn:
        return ArtifactRepo(txn).index_id(artifact_id)


# --- child process: an expiry killed before its release (DAT-077) ------------------------------


def _expire_child(argv: Sequence[str]) -> int:
    data_home, uid, sid, now, versions, days = argv
    from tests.support.store_fixtures import make_registry

    registry, cfg = make_registry(Path(data_home))
    record = registry.get_corpus(uid)
    store = SqliteCorpusStore.open(record, "write", cfg)
    try:
        ctx = commit_ctx(
            store, retention_versions=int(versions), retention_days=int(days), now=now, cfg=cfg
        )
        reports = run_expire(store, ctx, sid, now=now)
        releasable = sorted({v for r in reports for v in r.releasable_versions})
        print("committed " + json.dumps(releasable), flush=True)
        sys.stdin.readline()  # the test kills this process here, before any release
    finally:
        store.close()
    return 0


def _history_child(argv: Sequence[str]) -> int:
    (data_home,) = argv
    import retrellysrag.ingest.propagate as propagate
    from retrellysrag.ingest import history_unsearchable_handler
    from retrellysrag.storage.worker import JobContext, JobOutcome, run_worker
    from tests.support.store_fixtures import settings_for

    def unchanged(txn: object, ctx: CommitContext, source_id: str, **kw: object) -> object:
        return propagate.nothing_done()  # the seam: the unit commits and changes nothing

    propagate.unsearch_superseded = unchanged  # type: ignore[assignment]
    handler = history_unsearchable_handler(lambda jctx: commit_ctx(jctx.store))

    def blocking(jctx: JobContext) -> JobOutcome:
        real = jctx.checkpoint

        def once(unit_key: str, *args: object, **kwargs: object) -> None:
            real(unit_key, *args, **kwargs)  # type: ignore[arg-type]
            print(f"committed {unit_key}", flush=True)
            sys.stdin.readline()  # the test kills this process here, holding the job
            raise SystemExit(1)

        object.__setattr__(jctx, "checkpoint", once)
        return handler(jctx)

    run_worker(
        settings_for(Path(data_home)),
        kinds={"history_unsearchable": blocking},
        idle_exit_s=None,
    )
    return 0


if __name__ == "__main__":
    if len(sys.argv) == 3 and sys.argv[1] == "history":
        raise SystemExit(_history_child(sys.argv[2:]))
    if len(sys.argv) != 8 or sys.argv[1] != "expire":
        raise SystemExit(
            "usage: records expire <data_home> <uid> <sid> <now> <versions> <days>"
            " | records history <data_home>"
        )
    raise SystemExit(_expire_child(sys.argv[2:]))
