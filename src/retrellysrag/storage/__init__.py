"""Storage: the databases, the originals store, jobs, the worker lease and maintenance.

Callers import the `Protocol`s and the default implementations from here (STO-320, MST-040):

    from retrellysrag.storage import Registry, SqliteRegistry

The names load on first use, so importing `retrellysrag.storage` (or a codes module under it)
opens nothing and cannot form an import cycle with `config` or `model`.

The default classes `WorkerLease`, `Maintenance` and `Migrator` share their names with the
protocols, so the defaults are exported as `DefaultWorkerLease`, `DefaultMaintenance` and
`DefaultMigrator`.
"""

from __future__ import annotations

from types import ModuleType
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from retrellysrag.storage.copy import CopyOptions, CopyResult, copy_consistent
    from retrellysrag.storage.corpus import LeaseLost, SqliteCorpusStore
    from retrellysrag.storage.embeddings import SqliteVectorIndex
    from retrellysrag.storage.jobs import LeaseToken, SqliteJobQueue
    from retrellysrag.storage.keyword import SqliteKeywordIndex
    from retrellysrag.storage.lease import WorkerLease as DefaultWorkerLease
    from retrellysrag.storage.limits import raise_open_file_limit
    from retrellysrag.storage.maintenance import CheckReport, CollectReport, Finding
    from retrellysrag.storage.maintenance import Maintenance as DefaultMaintenance
    from retrellysrag.storage.migrate import Migrator as DefaultMigrator
    from retrellysrag.storage.originals import DirOriginalsStore
    from retrellysrag.storage.protocols import (
        CorpusStore,
        Coverage,
        DeleteSpaceReport,
        GenerationSweep,
        JobQueue,
        KeywordFields,
        KeywordFilters,
        KeywordIndex,
        KeywordTable,
        Maintenance,
        Migrator,
        OriginalsStore,
        RebuildReport,
        Registry,
        SpaceRecord,
        StoredVector,
        VectorIndex,
        VectorRow,
        WorkerLease,
    )
    from retrellysrag.storage.registry import SqliteRegistry
    from retrellysrag.storage.slots import CpuHeavySlots

PROTOCOLS = (
    "Registry",
    "CorpusStore",
    "OriginalsStore",
    "JobQueue",
    "WorkerLease",
    "Maintenance",
    "Migrator",
    "KeywordIndex",  # M1 P1 Task 16: default `SqliteKeywordIndex`
    "VectorIndex",  # M1 P1 Task 17: default `SqliteVectorIndex` (Task 18 adds the file methods)
)

# The index protocols of M1 and the values they take and return (spec 02 section 18). Tasks 16
# and 17 moved each protocol into `PROTOCOLS` when its default and contract suite arrived.
INDEX_NAMES = (
    "KeywordTable",
    "KeywordFields",
    "KeywordFilters",
    "SpaceRecord",
    "VectorRow",
    "StoredVector",
    "Coverage",
    "RebuildReport",
    "DeleteSpaceReport",
    "GenerationSweep",
)

# exported name -> (module, attribute)
_EXPORTS: dict[str, tuple[str, str]] = {
    **{name: ("protocols", name) for name in PROTOCOLS},
    **{name: ("protocols", name) for name in INDEX_NAMES},
    "SqliteRegistry": ("registry", "SqliteRegistry"),
    "SqliteCorpusStore": ("corpus", "SqliteCorpusStore"),
    "SqliteKeywordIndex": ("keyword", "SqliteKeywordIndex"),
    "SqliteVectorIndex": ("embeddings", "SqliteVectorIndex"),
    "DirOriginalsStore": ("originals", "DirOriginalsStore"),
    "SqliteJobQueue": ("jobs", "SqliteJobQueue"),
    "DefaultWorkerLease": ("lease", "WorkerLease"),
    "DefaultMaintenance": ("maintenance", "Maintenance"),
    "DefaultMigrator": ("migrate", "Migrator"),
    "LeaseToken": ("jobs", "LeaseToken"),
    "LeaseLost": ("corpus", "LeaseLost"),
    "CheckReport": ("maintenance", "CheckReport"),
    "CollectReport": ("maintenance", "CollectReport"),
    "Finding": ("maintenance", "Finding"),
    "CopyOptions": ("copy", "CopyOptions"),
    "CopyResult": ("copy", "CopyResult"),
    "copy_consistent": ("copy", "copy_consistent"),
    "raise_open_file_limit": ("limits", "raise_open_file_limit"),
    "CpuHeavySlots": ("slots", "CpuHeavySlots"),
}

__all__ = [
    "Registry",
    "CorpusStore",
    "OriginalsStore",
    "JobQueue",
    "WorkerLease",
    "Maintenance",
    "Migrator",
    "KeywordIndex",
    "VectorIndex",
    "KeywordTable",
    "KeywordFields",
    "KeywordFilters",
    "SpaceRecord",
    "VectorRow",
    "StoredVector",
    "Coverage",
    "RebuildReport",
    "DeleteSpaceReport",
    "GenerationSweep",
    "CheckReport",
    "CollectReport",
    "CopyOptions",
    "CopyResult",
    "CpuHeavySlots",
    "DefaultMaintenance",
    "DefaultMigrator",
    "DefaultWorkerLease",
    "DirOriginalsStore",
    "Finding",
    "LeaseLost",
    "LeaseToken",
    "SqliteCorpusStore",
    "SqliteJobQueue",
    "SqliteKeywordIndex",
    "SqliteRegistry",
    "SqliteVectorIndex",
    "copy_consistent",
    "raise_open_file_limit",
]


def _load(module: str) -> ModuleType:
    """Import one of the submodules named in `_EXPORTS`, by an explicit statement (SEC-305)."""
    if module == "protocols":
        from retrellysrag.storage import protocols as loaded
    elif module == "registry":
        from retrellysrag.storage import registry as loaded
    elif module == "corpus":
        from retrellysrag.storage import corpus as loaded
    elif module == "originals":
        from retrellysrag.storage import originals as loaded
    elif module == "jobs":
        from retrellysrag.storage import jobs as loaded
    elif module == "lease":
        from retrellysrag.storage import lease as loaded
    elif module == "maintenance":
        from retrellysrag.storage import maintenance as loaded
    elif module == "migrate":
        from retrellysrag.storage import migrate as loaded
    elif module == "copy":
        from retrellysrag.storage import copy as loaded
    elif module == "limits":
        from retrellysrag.storage import limits as loaded
    elif module == "slots":
        from retrellysrag.storage import slots as loaded
    elif module == "keyword":
        from retrellysrag.storage import keyword as loaded
    elif module == "embeddings":
        from retrellysrag.storage import embeddings as loaded
    else:  # pragma: no cover - `_EXPORTS` names only the modules above
        raise AssertionError(module)
    return loaded


def __getattr__(name: str) -> object:
    target = _EXPORTS.get(name)
    if target is None:
        raise AttributeError(f"module 'retrellysrag.storage' has no attribute {name!r}")
    module, attribute = target
    value = getattr(_load(module), attribute)
    globals()[name] = value
    return value


def __dir__() -> list[str]:
    return sorted({*globals(), *_EXPORTS})
