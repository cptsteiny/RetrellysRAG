"""The indexing entry point and the index text (spec 04 section 2.5; M1 P1 Task 19).

`index_changes` is called by ingestion inside its document transaction (ING-250, TIR-025). It
issues statements only through `txn` and the two indexes: no transaction control, no file
access, no model and no network. It raises no epoch either: `chunk_fts`, `chunk_trgm` and
`embeddings` are visible tables, so the caller's transaction raises the epoch with its own
reason (`document`, `propagation` or `artifact`, STO-151), and a caller that forgets is rolled
back by the store's guard.

The dual writes of a running keyword rebuild (STO-283) are not this module's: they happen
inside `KeywordIndex.add` and `remove`, whoever calls them, so every caller of the index gets
the same behaviour.

Error boundary: none. Nothing is caught here; every error (an unknown id is a `LookupError`)
propagates to the caller's document transaction, which rolls back, and the calling unit fails
(P2 classifies it).
"""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from types import MappingProxyType
from typing import TYPE_CHECKING

from retrellysrag.model.ids import sha256_hex
from retrellysrag.storage import KeywordFields
from retrellysrag.storage.artifacts import INDEX_ID_BASE, ArtifactRepo
from retrellysrag.storage.chunks import ChunkRepo

if TYPE_CHECKING:
    from retrellysrag.model.data import Chunk, DerivedArtifact
    from retrellysrag.storage import KeywordIndex, VectorIndex
    from retrellysrag.storage.corpus import WriteTxn

__all__ = [
    "EAGER_JOBS",
    "INDEXABLE_ARTIFACT_KINDS",
    "AddedChunk",
    "IndexDelta",
    "IndexingContext",
    "artifact_index_text",
    "build_index_text",
    "index_changes",
    "index_text_sha256",
    "keyword_fields",
]

EAGER_JOBS: Mapping[str, str] = MappingProxyType(
    {
        "enrich.context_prefix": "prefix",
        "graph.entities": "graph_update",
        "graph.llm_extraction": "extract",
    }
)
"""The job an `eager` switch names for added chunks (TIR-026, TIR-028), in hand-off order."""

INDEXABLE_ARTIFACT_KINDS = frozenset({"table_summary", "figure_description"})
"""The artifact kinds indexed beside chunks in M1 (TIR-029, TIR-053)."""

_HEADING_SEPARATOR = " > "


@dataclass(frozen=True)
class AddedChunk:
    """A chunk to index, with the index header ingestion supplies (TIR-027)."""

    chunk_id: str
    index_header: str | None


@dataclass(frozen=True)
class IndexingContext:
    """The corpus's indexes and switches for one call. `embed_fingerprint` is `None` until an
    embedder is assigned (RDM-110); `eager` holds the switches in `eager` mode."""

    keyword: KeywordIndex
    vectors: VectorIndex
    lexical: bool
    dense: bool
    embed_fingerprint: str | None
    eager: frozenset[str]


@dataclass(frozen=True)
class IndexDelta:
    """What one call changed: the index ids wanting a vector (id order), counts, the job names
    to enqueue after commit (TIR-026), and `reembed`, the indexed chunks whose index text
    changed in the call (id order), listed only while `index.dense` is on (TIR-063).

    The re-embed list lives in the `embed` job's parameters once the caller enqueues the job
    after the commit (TIR-063, STO-093): a crash between the commit and that enqueue loses it,
    and nothing lists those chunks again, until M1 P2 writes the job in the commit's transaction
    (TIR-063)."""

    wanting_vector: tuple[int, ...]
    counts: Mapping[str, int]
    jobs: tuple[str, ...]
    reembed: tuple[int, ...] = ()


def build_index_text(
    heading_path: Sequence[str], index_header: str | None, prefix: str | None, text: str
) -> str:
    """The index text of TIR-027: the heading path joined by `" > "`, the index header and the
    prefix, each line omitted when empty, joined by `\\n`; then an empty line and the text. With
    no line, the text alone, with no leading empty line."""
    lines = [
        line
        for line in (_HEADING_SEPARATOR.join(heading_path), index_header or "", prefix or "")
        if line
    ]
    if not lines:
        return text
    return "\n".join(lines) + "\n\n" + text


def index_text_sha256(index_text: str) -> str:
    """SHA-256 of the UTF-8 bytes of an index text (TIR-027, STO-102)."""
    return sha256_hex(index_text.encode("utf-8"))


def keyword_fields(
    heading_path: Sequence[str], index_header: str | None, prefix: str | None, text: str
) -> KeywordFields:
    """The keyword columns of TIR-027: line 1 (`heading`), line 2 (`header`), line 3
    (`prefix`) and the text (`body`); the index computes `ident` (STO-092)."""
    return KeywordFields(
        heading=_HEADING_SEPARATOR.join(heading_path),
        header=index_header or "",
        prefix=prefix or "",
        body=text,
    )


def artifact_index_text(heading_path: Sequence[str], text: str) -> str:
    """The index text of an indexable artifact (TIR-029): the grounding chunk's heading path,
    then the artifact text."""
    return build_index_text(heading_path, None, None, text)


def index_changes(
    txn: WriteTxn,
    ctx: IndexingContext,
    added: Sequence[AddedChunk],
    removed: Sequence[str],
    artifacts_added: Sequence[str],
    artifacts_removed: Sequence[str],
    changed: Sequence[AddedChunk] = (),
) -> IndexDelta:
    """Index added chunks and artifacts and unindex removed ones inside `txn` (TIR-025).

    Keyword rows are written only while `ctx.lexical` is on (STO-093); removes always run, so no
    row outlives its entry. Removed ids' vectors are orphaned in every space (STO-103). Artifact
    kinds outside `INDEXABLE_ARTIFACT_KINDS` are skipped and counted nowhere. An unknown chunk
    or artifact id is a `LookupError`, raised before any write.

    `changed` holds chunks that stay indexed while their index text changes: a new
    `index_header` (spec 04 section 2.4) or a context prefix that became or left `valid`
    (TIR-125). For each one that is indexed, and is neither added nor removed in this call, the
    keyword row is replaced from the new index text through `KeywordIndex.remove` then `add`, so
    a running rebuild's dual writes follow (STO-283), and with `ctx.dense` on the chunk is
    listed in `IndexDelta.reembed`; its vector is not orphaned (TIR-063, STO-109)."""
    chunk_repo = ChunkRepo(txn)
    artifact_repo = ArtifactRepo(txn)

    # 1. Resolve every id first, so an unknown one writes nothing.
    added_chunks = [(item, _chunk(chunk_repo, item.chunk_id)) for item in added]
    removed_seqs = chunk_repo.chunk_seqs(removed)
    unknown = [chunk_id for chunk_id in removed if chunk_id not in removed_seqs]
    if unknown:
        raise LookupError(f"no such chunk: {unknown[0]}")
    added_artifacts = _indexable(artifact_repo, artifacts_added)
    removed_artifacts = _indexable(artifact_repo, artifacts_removed)
    changed_chunks = _changed(chunk_repo, changed, {i.chunk_id for i in added}, set(removed))

    # 2. Added chunks: heading path, index header, valid context prefix, text (TIR-027).
    keyword_added = 0
    for item, chunk in added_chunks:
        if ctx.lexical:
            prefix = artifact_repo.valid_context_prefix(chunk.chunk_id)
            fields = keyword_fields(chunk.heading_path, item.index_header, prefix, chunk.text)
            ctx.keyword.add(txn, _seq(chunk), fields)
            keyword_added += 1

    # 3. Added indexable artifacts, under their index ids (TIR-029, STO-096, STO-108).
    for index_id, artifact in added_artifacts:
        if ctx.lexical:
            heading_path = _grounding_heading_path(chunk_repo, artifact_repo, artifact)
            fields = KeywordFields(
                heading=_HEADING_SEPARATOR.join(heading_path),
                header="",
                prefix="",
                body=_artifact_text(artifact),
            )
            ctx.keyword.add(txn, index_id, fields)
            keyword_added += 1

    # 4. Removed chunks and artifacts: keyword rows (whatever `lexical`) and vectors. The caller
    # deletes no `chunks` row before this, so the trigram old-text rule holds (STO-094).
    removed_ids = sorted({*removed_seqs.values(), *(i for i, _ in removed_artifacts)})
    orphaned = 0
    if removed_ids:
        ctx.keyword.remove(txn, removed_ids)
        orphaned = ctx.vectors.orphan(txn, removed_ids)

    # 5. Changed chunks: the row rebuilt from the new index text, remove then add (TIR-025).
    # The remove runs whatever `lexical`, like step 4, so no row with the old index text
    # outlives the change while lexical is off (TIR-063, STO-093).
    keyword_replaced = 0
    if changed_chunks:
        ctx.keyword.remove(txn, sorted(_seq(c) for _, c in changed_chunks))
    if ctx.lexical:
        for item, chunk in changed_chunks:
            prefix = artifact_repo.valid_context_prefix(chunk.chunk_id)
            fields = keyword_fields(chunk.heading_path, item.index_header, prefix, chunk.text)
            ctx.keyword.add(txn, _seq(chunk), fields)
            keyword_replaced += 1
    reembed = sorted(_seq(c) for _, c in changed_chunks) if ctx.dense else []

    # 6. The dual writes are inside the index (STO-283); no graph rows exist in M1.

    # 7. Ids wanting a vector for the assigned fingerprint (TIR-026); every added id before an
    # embedder is assigned (RDM-110).
    wanting: list[int] = []
    if ctx.dense:
        candidates = sorted({*(_seq(c) for _, c in added_chunks), *(i for i, _ in added_artifacts)})
        if ctx.embed_fingerprint is None:
            wanting = candidates
        elif candidates:
            have = ctx.vectors.get_vectors(txn, ctx.embed_fingerprint, candidates)
            wanting = [index_id for index_id in candidates if index_id not in have]

    # 8. Jobs: `embed` when a vector is wanted, then each eager switch's job (ING-251).
    jobs: list[str] = []
    if ctx.dense and (wanting or reembed):
        jobs.append("embed")
    if added:
        jobs.extend(job for switch, job in EAGER_JOBS.items() if switch in ctx.eager)

    counts = {
        "keyword_added": keyword_added,
        "keyword_removed": len(removed_ids),
        "vectors_orphaned": orphaned,
        "artifacts_indexed": len(added_artifacts),
        "artifacts_removed": len(removed_artifacts),
        "wanting_vector": len(wanting),
        "keyword_replaced": keyword_replaced,
        "reembed": len(reembed),
    }
    return IndexDelta(
        wanting_vector=tuple(wanting),
        counts=MappingProxyType(counts),
        jobs=tuple(jobs),
        reembed=tuple(reembed),
    )


def _chunk(repo: ChunkRepo, chunk_id: str) -> Chunk:
    chunk = repo.get_chunk(chunk_id)
    if chunk is None:
        raise LookupError(f"no such chunk: {chunk_id}")
    return chunk


def _changed(
    repo: ChunkRepo, changed: Sequence[AddedChunk], added: set[str], removed: set[str]
) -> list[tuple[AddedChunk, Chunk]]:
    """The `changed` items to apply, once each (the last item of an id wins): indexed, and
    neither added (the add writes the whole row) nor removed in the call. `LookupError` for an
    unknown id."""
    latest = {item.chunk_id: item for item in changed}
    found: list[tuple[AddedChunk, Chunk]] = []
    for chunk_id, item in latest.items():
        chunk = _chunk(repo, chunk_id)
        if chunk.indexed and chunk_id not in added and chunk_id not in removed:
            found.append((item, chunk))
    return found


def _seq(chunk: Chunk) -> int:
    if chunk.chunk_seq is None:  # a stored chunk always has one
        raise LookupError(f"chunk {chunk.chunk_id} has no chunk_seq")
    return chunk.chunk_seq


def _indexable(
    repo: ArtifactRepo, artifact_ids: Sequence[str]
) -> list[tuple[int, DerivedArtifact]]:
    """(index id, artifact) for the indexable kinds among `artifact_ids`, in the given order;
    `LookupError` for an unknown id."""
    found: list[tuple[int, DerivedArtifact]] = []
    for artifact_id in artifact_ids:
        artifact = repo.get(artifact_id)
        if artifact is None or artifact.artifact_seq is None:
            raise LookupError(f"no such artifact: {artifact_id}")
        if artifact.kind in INDEXABLE_ARTIFACT_KINDS:
            found.append((INDEX_ID_BASE + artifact.artifact_seq, artifact))
    return found


def _grounding_heading_path(
    chunk_repo: ChunkRepo, artifact_repo: ArtifactRepo, artifact: DerivedArtifact
) -> tuple[str, ...]:
    """The heading path of the artifact's grounding chunk (TIR-029); empty when none."""
    grounding = artifact_repo.grounding_chunk(artifact.artifact_id)
    if grounding is None:
        return ()
    chunk = chunk_repo.get_chunk(grounding)
    return () if chunk is None else chunk.heading_path


def _artifact_text(artifact: DerivedArtifact) -> str:
    if artifact.text is None:  # only a tombstoned artifact has none (DAT-164)
        raise ValueError(f"artifact {artifact.artifact_id} has no text to index")
    return artifact.text
