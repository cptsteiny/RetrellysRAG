"""The records of spec 01 (master section 3.3: `model/` holds its dataclasses; STO-320).

Frozen dataclasses with the fields of spec 01's tables in their order (sections 2.1 to 2.3, 3,
4 and 8.1), followed by the physical additions of spec 02 section 5 that callers need. Lists
are tuples and maps are read-only mappings. The storage repositories return and accept these;
no database or third-party type appears in them (MST-041).

`original` (spec 01 section 2.2) has no class here: `OriginalRecord` of `storage.originals`
covers it.

Each record checks at construction that a field typed with one of the literals below holds
one of its values (or `None` where the field is optional). The `ValueError` names the field,
never the value, because a value may be document text.
"""

from __future__ import annotations

import dataclasses
import functools
import types
import typing
from collections.abc import Mapping
from dataclasses import dataclass
from typing import Literal

__all__ = [
    "ArtifactKind",
    "ArtifactStatus",
    "BlockType",
    "Chunk",
    "ChunkPlacement",
    "ChunkRegion",
    "CoordOrigin",
    "DateCandidate",
    "DateKind",
    "DatePrecision",
    "DerivationLink",
    "DerivedArtifact",
    "DocumentCommit",
    "ExtractedText",
    "Generator",
    "GeneratorKind",
    "HeaderKind",
    "IngestState",
    "InputKind",
    "LedgerEvent",
    "LedgerKind",
    "LinkRole",
    "OriginRecord",
    "OriginalState",
    "OsMetaKind",
    "ParseStatus",
    "SecretFinding",
    "SecretScanMode",
    "Source",
    "SourceStatus",
    "SourceVersion",
    "TableCell",
    "TableRecord",
    "Unit",
    "UriKind",
    "VcsKind",
    "VersionStatus",
]

# --- enumerations (spec 01 tables; spec 02 section 5 for the physical ones) --------------------

SourceStatus = Literal["active", "removed"]
UriKind = Literal["file", "url", "git_file"]
VersionStatus = Literal["current", "superseded", "removed", "expired"]
ParseStatus = Literal["ok", "partial", "failed", "no_text"]
OriginalState = Literal["stored", "purged", "not_stored"]
SecretScanMode = Literal["off", "report", "mask"]
IngestState = Literal["acquired", "indexed", "recorded", "failed"]  # spec 02 section 5, ING-002
LedgerKind = Literal[
    "added",
    "superseded",
    "removed",
    "expired",
    "reprocessed",
    "original_stored",
    "original_purged",
]
BlockType = Literal["paragraph", "code", "table", "figure", "list", "heading", "formula"]
CoordOrigin = Literal["top-left", "bottom-left"]
Unit = Literal["pt", "px"]
DateKind = Literal[
    "embedded_created",
    "embedded_modified",
    "frontmatter",
    "header_date",
    "body_mention",
    "git_first",
    "git_last",
    "http_last_modified",
    "fs_birth",
    "fs_mtime",
]
DatePrecision = Literal["year", "month", "day", "datetime"]
OsMetaKind = Literal["zone_identifier", "macos_wherefroms", "xdg_origin"]
VcsKind = Literal["git"]
HeaderKind = Literal["none", "column", "row"]  # spec 02 section 5, `table_cells`
ArtifactKind = Literal[
    "context_prefix",
    "table_summary",
    "figure_description",
    "entity",
    "relation",
    "community_report",
    "corpus_card",
]
ArtifactStatus = Literal["valid", "stale", "tombstoned"]
GeneratorKind = Literal["llm", "local_model", "algorithm"]
InputKind = Literal["chunk", "artifact"]
LinkRole = Literal["support", "context", "member"]


# --- the literal check ------------------------------------------------------------------------


@functools.cache
def _literal_fields(cls: type) -> tuple[tuple[str, frozenset[object], bool], ...]:
    """(field, allowed values, optional) for every field of `cls` typed with a literal."""
    hints = typing.get_type_hints(cls)
    found: list[tuple[str, frozenset[object], bool]] = []
    for field in dataclasses.fields(cls):
        hint = hints[field.name]
        optional = False
        origin = typing.get_origin(hint)
        if origin is typing.Union or origin is types.UnionType:
            args = [a for a in typing.get_args(hint) if a is not type(None)]
            optional = len(args) < len(typing.get_args(hint))
            if len(args) != 1:
                continue
            hint = args[0]
        if typing.get_origin(hint) is Literal:
            found.append((field.name, frozenset(typing.get_args(hint)), optional))
    return tuple(found)


class _Checked:
    """Mixin: refuse a literal field that holds none of its values."""

    def __post_init__(self) -> None:
        for name, allowed, optional in _literal_fields(type(self)):
            value = getattr(self, name)
            if value is None and optional:
                continue
            if value not in allowed:
                raise ValueError(f"{type(self).__name__}.{name} is not one of its allowed values")


# --- spec 01 section 2.1 ----------------------------------------------------------------------


@dataclass(frozen=True)
class Source(_Checked):
    """A source (spec 01 section 2.1); `removed_by_user` is spec 02's addition (ING-044)."""

    source_id: str
    corpus_uid: str
    canonical_uri: str
    uri_kind: UriKind
    title: str | None
    mimetype: str | None
    authority_class: str | None
    tags: tuple[str, ...]
    status: SourceStatus
    current_version_id: str | None
    first_seen_at: str
    removed_by_user: bool = False


@dataclass(frozen=True)
class SourceVersion(_Checked):
    """A source version (spec 01 section 2.1); `ingest_state` is spec 02's addition (ING-002).
    DAT-071 lists the fields that may change after creation; the repository enforces it."""

    source_version_id: str
    source_id: str
    content_sha256: str
    size_bytes: int
    source_modified_at: str | None
    source_mtime_ns: int | None
    status: VersionStatus
    ingested_at: str
    superseded_at: str | None
    removed_at: str | None
    expired_at: str | None
    replaced_by: str | None
    parser_name: str | None
    parser_version: str | None
    extracted_text_sha256: str | None
    processing_fingerprint: str | None
    parse_status: ParseStatus | None
    doc_properties: Mapping[str, object] | None
    scope_hints: Mapping[str, object] | None
    page_count: int | None
    language: str | None
    original_state: OriginalState
    original_has_secret: bool
    secret_scan_mode: SecretScanMode | None
    secret_rules_version: str | None
    searchable: bool
    ingest_state: IngestState


# --- spec 01 section 2.2 ----------------------------------------------------------------------


@dataclass(frozen=True)
class ExtractedText(_Checked):
    """The extracted text of a version, uncompressed (compression is the repository's,
    STO-075)."""

    source_version_id: str
    text: str
    text_sha256: str
    char_count: int
    line_count: int


@dataclass(frozen=True)
class SecretFinding(_Checked):
    """One finding of the secret scan (spec 01 section 2.2, DAT-060). Holds no secret."""

    source_version_id: str
    rule_id: str
    rules_version: str
    char_start: int
    char_end: int
    line_start: int
    line_end: int


@dataclass(frozen=True)
class LedgerEvent(_Checked):
    """An append-only ledger event (spec 01 section 2.2, DAT-073)."""

    event_id: str
    at: str
    source_id: str
    source_version_id: str | None
    kind: LedgerKind
    detail: Mapping[str, object]


# --- spec 01 section 2.3 ----------------------------------------------------------------------


@dataclass(frozen=True)
class Chunk(_Checked):
    """A chunk (spec 01 section 2.3). `indexed` (DAT-012), `token_count` and `chunk_seq` are
    spec 02's additions; `chunk_seq` is None until the chunk is stored."""

    chunk_id: str
    source_id: str
    text: str
    text_sha256: str
    heading_path: tuple[str, ...]
    occurrence: int
    block_type: BlockType
    index_header: str | None
    chunker_name: str
    chunker_version: str
    indexed: bool = False
    token_count: int | None = None
    chunk_seq: int | None = None


@dataclass(frozen=True)
class ChunkPlacement(_Checked):
    """Where a chunk sits in one version (spec 01 section 2.3), with the logical chunk ids;
    the repository maps them to `chunk_seq`, `parent_seq`, `prev_seq` and `next_seq`."""

    chunk_id: str
    source_version_id: str
    ordinal: int
    char_start: int
    char_end: int
    line_start: int
    line_end: int
    page_start: int | None
    page_end: int | None
    page_label: str | None
    table_id: str | None
    figure_id: str | None
    cell_range: str | None
    symbol_path: str | None
    byte_start: int | None
    byte_end: int | None
    native: Mapping[str, object] | None
    parent_chunk_id: str | None
    prev_chunk_id: str | None
    next_chunk_id: str | None


@dataclass(frozen=True)
class ChunkRegion(_Checked):
    """One box of a placement (spec 01 section 2.3). `ordinal` is the placement key of spec
    02's `chunk_regions`."""

    chunk_id: str
    source_version_id: str
    region_no: int
    page: int
    x0: float
    y0: float
    x1: float
    y1: float
    coord_origin: CoordOrigin
    unit: Unit
    page_width: float
    page_height: float
    char_start: int | None
    char_end: int | None
    ordinal: int


# --- spec 01 sections 3 and 4 -----------------------------------------------------------------


@dataclass(frozen=True)
class DateCandidate(_Checked):
    """A date found for a version (spec 01 section 3). Never edited (DAT-092)."""

    candidate_id: str
    source_version_id: str
    kind: DateKind
    value: str
    precision: DatePrecision
    found_in: str
    raw_text: str | None
    char_start: int | None
    char_end: int | None
    confidence: float
    extractor: str


@dataclass(frozen=True)
class OriginRecord(_Checked):
    """Where a version came from (spec 01 section 4, D-016). Every field outside the identity
    group is best-effort and nullable."""

    origin_id: str
    source_id: str
    source_version_id: str
    acquired_at: str
    acquired_on_host: str
    fs_path: str | None
    fs_relative_path: str | None
    fs_birthtime: str | None
    os_meta_kind: OsMetaKind | None
    os_download_url: str | None
    os_referrer_url: str | None
    os_zone_id: int | None
    fetch_requested_url: str | None
    fetch_final_url: str | None
    fetch_at: str | None
    http_status: int | None
    content_type: str | None
    http_etag: str | None
    http_last_modified: str | None
    vcs_kind: VcsKind | None
    vcs_remote_url: str | None
    vcs_commit: str | None
    vcs_commit_date: str | None
    vcs_branch: str | None
    vcs_relative_path: str | None
    vcs_dirty: bool | None


# --- tables (spec 02 section 5, ING-140) ------------------------------------------------------


@dataclass(frozen=True)
class TableRecord(_Checked):
    """A table of a version: its key and spec 02's `tables` columns (meaning: spec 03)."""

    source_version_id: str
    table_id: str
    n_rows: int
    n_cols: int
    page: int | None
    x0: float | None
    y0: float | None
    x1: float | None
    y1: float | None
    coord_origin: CoordOrigin | None
    unit: Unit | None
    caption: str | None


@dataclass(frozen=True)
class TableCell(_Checked):
    """One cell of a table: its key and spec 02's `table_cells` columns."""

    source_version_id: str
    table_id: str
    row_idx: int
    col_idx: int
    row_span: int
    col_span: int
    text: str
    header_kind: HeaderKind
    page: int | None
    x0: float | None
    y0: float | None
    x1: float | None
    y1: float | None


# --- spec 01 section 8.1 ----------------------------------------------------------------------


@dataclass(frozen=True)
class Generator(_Checked):
    """The generator record of an artifact (spec 01 section 8.1)."""

    generator_kind: GeneratorKind
    provider: str | None
    model: str | None
    model_version: str | None
    prompt_sha256: str | None
    parameters: Mapping[str, object]
    code_version: str
    generator_fingerprint: str


@dataclass(frozen=True)
class DerivationLink(_Checked):
    """One input of an artifact (spec 01 section 8.1)."""

    artifact_id: str
    input_kind: InputKind
    input_id: str
    input_hash: str
    role: LinkRole
    support_start: int | None
    support_end: int | None


@dataclass(frozen=True)
class DerivedArtifact(_Checked):
    """A derived artifact (spec 01 section 8.1). `text` is None once tombstoned;
    `artifact_seq` (STO-108) is None until the artifact is stored."""

    artifact_id: str
    corpus_uid: str
    kind: ArtifactKind
    text: str | None
    text_sha256: str
    generator: Generator
    input_fingerprint: str
    status: ArtifactStatus
    generated_at: str
    invalidated_at: str | None
    invalid_reason: str | None
    artifact_seq: int | None = None


# --- one document transaction -----------------------------------------------------------------


@dataclass(frozen=True)
class DocumentCommit:
    """What one document transaction writes (spec 01 section 9, step 1). `artifacts` holds the
    table summaries with their links."""

    source: Source
    version: SourceVersion
    text: ExtractedText
    chunks: tuple[Chunk, ...]
    placements: tuple[ChunkPlacement, ...]
    regions: tuple[ChunkRegion, ...]
    tables: tuple[TableRecord, ...]
    cells: tuple[TableCell, ...]
    secret_findings: tuple[SecretFinding, ...]
    date_candidates: tuple[DateCandidate, ...]
    origin: OriginRecord | None
    artifacts: tuple[tuple[DerivedArtifact, tuple[DerivationLink, ...]], ...]
