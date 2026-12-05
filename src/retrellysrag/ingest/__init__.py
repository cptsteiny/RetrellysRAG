"""Ingestion: the document commit and change propagation (spec 01 section 9; spec 03).

M1 P1 holds the commit of one document and the propagation of supersession, removal, expiry,
reprocessing and searchable history turned off (Task 20). Every operation runs inside its
caller's write transaction.
"""

from __future__ import annotations

from retrellysrag.ingest.commit import CommitContext, PropagationReport, commit_version
from retrellysrag.ingest.propagate import (
    Regeneration,
    audit_lost,
    expire_versions,
    history_unsearchable_handler,
    regenerate_artifact,
    release_originals,
    remove_source,
    reprocess_version,
    unsearch_superseded,
)

__all__ = [
    "CommitContext",
    "PropagationReport",
    "Regeneration",
    "audit_lost",
    "commit_version",
    "expire_versions",
    "history_unsearchable_handler",
    "regenerate_artifact",
    "release_originals",
    "remove_source",
    "reprocess_version",
    "unsearch_superseded",
]
