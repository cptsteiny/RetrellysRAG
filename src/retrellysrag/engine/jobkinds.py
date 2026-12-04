"""The production job kinds the worker runs (M1 P1 plan Task 21; spec 02 STO-161, STO-282,
STO-283; spec 01 DAT-074).

`production_kinds()` maps each job kind P1 ships to its handler. The storage handlers come from
`storage/rebuild.py`; `history_unsearchable` is Task 20's handler, which takes a builder of its
`CommitContext`: `_commit_context` reads the corpus's effective settings (the user layer of the
store's configuration with the corpus layer, CFG-003, CFG-006) and its switches in one read
transaction. Nothing here catches an error: the worker classes what a handler raises.
"""

from __future__ import annotations

import json

from retrellysrag.config.corpus_layer import corpus_layer
from retrellysrag.ingest import CommitContext, history_unsearchable_handler
from retrellysrag.model.timefmt import utc_now
from retrellysrag.storage.corpus import ReadTxn
from retrellysrag.storage.embeddings import SqliteVectorIndex
from retrellysrag.storage.keyword import SqliteKeywordIndex
from retrellysrag.storage.rebuild import (
    collect_orphans_job,
    corpus_lexical,
    rebuild_keyword_index_job,
    rebuild_vector_file_job,
)
from retrellysrag.storage.settings import CorpusSettings
from retrellysrag.storage.worker import JobContext, JobHandler
from retrellysrag.tiers import IndexingContext

__all__ = ["production_kinds"]

_DENSE_SWITCH_KEY = 'tiers.switches."index.dense"'


def _switch_on(txn: ReadTxn, key: str) -> bool:
    """A switch row of `corpus_settings` holding a JSON boolean; on without one (a T1 corpus,
    until P3 derives the switches from the tier)."""
    rows = txn.query("SELECT value_json FROM corpus_settings WHERE key = ?", (key,))
    if not rows:
        return True
    try:
        value = json.loads(str(rows[0][0]))
    except (ValueError, TypeError):
        return True
    return value if isinstance(value, bool) else True


def _commit_context(ctx: JobContext) -> CommitContext:
    """The context of the history job's commits, from the corpus's settings."""
    store = ctx.store
    cfg = store._cfg  # noqa: SLF001 - the configuration the store was opened with
    meta = store.meta()
    settings = CorpusSettings(store)
    with store.read() as txn:
        layer = corpus_layer(
            settings.rows(txn), corpus_id=meta.corpus_id, meta=meta, facts=settings.facts(txn)
        )
        lexical = corpus_lexical(txn)
        dense = _switch_on(txn, _DENSE_SWITCH_KEY)
        active = txn.query(
            "SELECT model_fingerprint FROM embedding_spaces WHERE state = 'active'"
            " ORDER BY model_fingerprint LIMIT 1"
        )
    snap = cfg.snapshot().with_corpus(layer)
    return CommitContext(
        store=store,
        indexing=IndexingContext(
            keyword=SqliteKeywordIndex(),
            vectors=SqliteVectorIndex(store, cfg, store.record.path),
            lexical=lexical,
            dense=dense,
            embed_fingerprint=str(active[0][0]) if active else None,
            eager=frozenset(),
        ),
        history_searchable=bool(snap.get("ingest.history.searchable")),
        retention_versions=int(snap.get("ingest.history.retention_versions")),  # type: ignore[arg-type]
        retention_days=int(snap.get("ingest.history.retention_days")),  # type: ignore[arg-type]
        now=utc_now(),
    )


def production_kinds() -> dict[str, JobHandler]:
    """The handler of each production job kind of P1."""
    return {
        "rebuild_keyword_index": rebuild_keyword_index_job,
        "rebuild_vector_file": rebuild_vector_file_job,
        "collect_orphans": collect_orphans_job,
        "history_unsearchable": history_unsearchable_handler(_commit_context),
    }
