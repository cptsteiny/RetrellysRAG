"""Records the registry and the corpus store return (master section 3.3, MST-041).

Frozen dataclasses only: callers never see a `sqlite3.Row` or a database type.
"""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
from typing import Literal

LocationKind = Literal["home", "external"]
CorpusState = Literal["active", "deleting", "missing"]


@dataclass(frozen=True)
class CorpusRecord:
    """One row of the registry's `corpora` table. `path` is the directory (STO-016)."""

    corpus_uid: str
    corpus_id: str
    path: Path
    location_kind: LocationKind
    state: CorpusState
    created_at: str
    registered_at: str


@dataclass(frozen=True)
class CorpusMeta:
    """The `corpus_meta` rows every corpus database holds (spec 02 section 5)."""

    corpus_uid: str
    corpus_id: str
    schema_version: int
    min_compatible_version: int
    created_at: str


@dataclass(frozen=True)
class EpochState:
    """The `index_epoch` row (STO-150, STO-154)."""

    epoch: int
    changed_at: str
    last_reason: str
    graph_generation: int


@dataclass(frozen=True)
class RediscoverReport:
    """What `rediscover_corpora` did (STO-033). `registered` holds corpus ids; the other
    lists hold directory names (`duplicate_uid`, `id_clash`) or registered paths
    (`lost_external`)."""

    registered: tuple[str, ...]
    duplicate_uid: tuple[str, ...]
    id_clash: tuple[str, ...]
    lost_external: tuple[str, ...]


@dataclass(frozen=True)
class DeleteReport:
    """What `delete_corpus` removed (STO-017)."""

    corpus_uid: str
    bytes_freed: int
