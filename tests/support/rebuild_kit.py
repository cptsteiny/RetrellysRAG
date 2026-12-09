"""The rebuild test kit: the corpus environment, job runners and keyword helpers that
`tests/storage/test_rebuild.py` and `tests/storage/test_lease_start_checks.py` share (I1 plan
Task 12; Task 8 open item 2; concurrency audit, `test_lease_start_checks.py` coupling note).

- `KEnv` is one corpus with its write store and queue and the token of generation 1, made
  with `registry.create_corpus` (the migration scripts run) or, with `template=True`, from a
  copy of the template database (I1 plan choice 6).
- `run_job` runs one job's handler directly; `worker_run` runs the real worker loop in this
  process until it has been idle for `idle_exit_s`; `worker_until` runs the loop on a thread
  until a condition holds and then stops it, so no test waits an idle exit after its work.
- Timings come from `tests/support/timing.py` (RDM-224 (1)).
"""

from __future__ import annotations

import threading
from collections.abc import Callable, Iterator, Sequence
from contextlib import contextmanager
from pathlib import Path

import pytest

from retrellysrag.engine.jobkinds import production_kinds
from retrellysrag.model.data import DocumentCommit
from retrellysrag.storage import rebuild as rebuild_module
from retrellysrag.storage.corpus import SqliteCorpusStore
from retrellysrag.storage.embeddings import INDEXABLE_ARTIFACT_KINDS
from retrellysrag.storage.jobs import JobRecord, LeaseToken, SqliteJobQueue
from retrellysrag.storage.keyword import SqliteKeywordIndex
from retrellysrag.storage.worker import JobContext, JobOutcome, JobStopped, run_worker
from tests.support import records, timing
from tests.support.lease_kit import WAIT_S
from tests.support.procs import wait_for
from tests.support.store_fixtures import make_corpus, make_registry, settings_for

__all__ = [
    "BASE",
    "FP",
    "WAIT_S",
    "WEIGHTS",
    "KEnv",
    "block_text",
    "job_of",
    "migrations_with_rebuild",
    "rowids",
    "run_job",
    "scored",
    "spy_checkpoints",
    "table_names",
    "use_scripts",
    "worker_run",
    "worker_until",
]

BASE = 2**62  # the first artifact index id (STO-096)
WEIGHTS = (1.0, 1.0, 1.0, 1.0, 1.0)
FP = records.FINGERPRINT


def block_text(n: int) -> str:
    """Block `n`'s text: `w<n>` is unique, `common` and the substring `zqx` are in every block."""
    return f"w{n} common tok{n % 13} zqx{n}"


class KEnv:
    """One corpus with its write store and queue, and the token of generation 1."""

    def __init__(
        self,
        data_home: Path,
        corpus_id: str = "alpha",
        *,
        template: bool = False,
        **overrides: object,
    ) -> None:
        self.data_home = data_home
        self.registry, self.cfg = make_registry(data_home, **overrides)
        if template:
            self.record = make_corpus(self.registry, corpus_id)
        else:
            self.record = self.registry.create_corpus(corpus_id)
        self.uid = self.record.corpus_uid
        self.store = SqliteCorpusStore.open(self.record, "write", self.cfg)
        self.queue = SqliteJobQueue(self.store, self.cfg)
        self.token = LeaseToken(self.uid, "holder", 1)
        self.set_fence(1)
        self.next_block = 0
        self.docs: list[DocumentCommit] = []
        self._ctx: object | None = None

    def set_fence(self, generation: int) -> None:
        with self.store.write(name="test.fence") as txn:
            txn.execute(
                "UPDATE corpus_meta SET value = ? WHERE key = 'lease_generation'",
                (str(generation),),
            )

    def set(self, key: str, value: object) -> None:
        self.cfg.write_user(key, value, actor="test")

    def ctx(self, **kw: object) -> records.CommitContext:
        kw.setdefault("dense", False)
        return records.commit_ctx(self.store, cfg=self.cfg, **kw)  # type: ignore[arg-type]

    def seed(
        self,
        n_docs: int,
        blocks: int,
        *,
        table_docs: int = 0,
        first_doc_blocks: int | None = None,
    ) -> list[DocumentCommit]:
        """`n_docs` documents of `blocks` blocks (the first of `first_doc_blocks`); the first
        `table_docs` of them also carry a table of blocks 0 and 1 with a `table_summary`."""
        ctx = self.ctx()
        made: list[DocumentCommit] = []
        for number in range(n_docs):
            count = blocks if number or first_doc_blocks is None else first_doc_blocks
            texts = [block_text(self.next_block + i) for i in range(count)]
            self.next_block += count
            d = records.doc(
                self.uid,
                f"file:d{len(self.docs)}",
                [(("H", f"s{len(self.docs)}"), t) for t in texts],
                tables=(0, 1) if number < table_docs else (),
                table_summary=f"summary{len(self.docs)} tablesum" if number < table_docs else None,
            )
            records.run_commit(self.store, ctx, d)
            self.docs.append(d)
            made.append(d)
        return made

    def rows(self, sql: str, params: Sequence[object] = ()) -> list[tuple]:
        with self.store.read() as txn:
            return txn.query(sql, params)

    def one(self, sql: str, params: Sequence[object] = ()) -> object:
        return self.rows(sql, params)[0][0]

    def meta(self, key: str) -> str | None:
        found = self.rows("SELECT value FROM corpus_meta WHERE key = ?", (key,))
        return None if not found else str(found[0][0])

    def indexed_ids(self) -> set[int]:
        """Indexed chunks plus valid indexable artifacts: the rows a keyword table should hold."""
        chunks = {int(r[0]) for r in self.rows("SELECT chunk_seq FROM chunks WHERE indexed = 1")}
        marks = ", ".join("?" for _ in INDEXABLE_ARTIFACT_KINDS)
        arts = {
            BASE + int(r[0])
            for r in self.rows(
                "SELECT artifact_seq FROM derived_artifacts WHERE status = 'valid'"
                f" AND kind IN ({marks})",
                INDEXABLE_ARTIFACT_KINDS,
            )
        }
        return chunks | arts

    def close(self) -> None:
        self.store.close()


# --- reads ----------------------------------------------------------------------------------


def rowids(store: SqliteCorpusStore, table: str = "chunk_fts") -> set[int]:
    with store.read() as txn:
        return {int(r[0]) for r in txn.query(f"SELECT id FROM {table}_docsize")}


def table_names(store: SqliteCorpusStore) -> set[str]:
    with store.read() as txn:
        return {str(r[0]) for r in txn.query("SELECT name FROM sqlite_master")}


def scored(store: SqliteCorpusStore, expression: str) -> list[tuple[int, float]]:
    with store.read() as txn:
        return SqliteKeywordIndex().search(txn, expression, weights=WEIGHTS, limit=50)


def job_of(env: KEnv, job_id: str) -> JobRecord:
    return env.queue.get(job_id)


# --- running jobs ---------------------------------------------------------------------------


@contextmanager
def spy_checkpoints(
    queue: SqliteJobQueue, after: Callable[[str], None] | None = None
) -> Iterator[list[str]]:
    """Record the unit keys `queue.checkpoint` commits, and call `after(key)` after each."""
    keys: list[str] = []
    real = queue.checkpoint
    own = queue.__dict__.get("checkpoint")  # an outer spy, restored afterwards

    def spy(lease, job_id, unit_key, progress, apply, **kw):  # type: ignore[no-untyped-def]
        real(lease, job_id, unit_key, progress, apply, **kw)
        keys.append(unit_key)
        if after is not None:
            after(unit_key)

    queue.checkpoint = spy  # type: ignore[method-assign]
    try:
        yield keys
    finally:
        if own is None:
            del queue.checkpoint
        else:
            queue.checkpoint = own  # type: ignore[method-assign]


def run_job(
    env: KEnv,
    handler: Callable[[JobContext], JobOutcome],
    kind: str,
    *,
    stop_after: int | None = None,
) -> JobOutcome | None:
    """Claim the next `kind` job and run `handler` on it. With `stop_after`, the job stops after
    that many checkpoints in this run and is requeued (None is returned)."""
    job = env.queue.claim_next(env.token, kinds=(kind,))
    assert job is not None
    stop = threading.Event()
    count = [0]

    def after(_key: str) -> None:
        count[0] += 1
        if stop_after is not None and count[0] >= stop_after:
            stop.set()

    ctx = JobContext(job, env.token, env.queue, env.store, stop_event=stop)
    with spy_checkpoints(env.queue, after):
        try:
            outcome = handler(ctx)
        except JobStopped:
            env.queue.requeue(env.token, job.job_id)
            return None
    env.queue.finish(
        env.token,
        job.job_id,
        outcome.state,
        result=outcome.result,
        report=outcome.report,
        error_code=outcome.error_code,
    )
    return outcome


def worker_run(
    env: KEnv,
    kinds: dict | None = None,
    *,
    idle_exit_s: float | None = timing.IDLE_EXIT_S,
    stop: threading.Event | None = None,
) -> None:
    """The real worker loop over the data home, in this thread, with the production kinds
    unless `kinds` is given; it ends after `idle_exit_s` idle (None: only when `stop` is set)."""
    run_worker(
        settings_for(env.data_home),
        kinds=production_kinds() if kinds is None else kinds,
        idle_exit_s=idle_exit_s,
        stop=stop,
    )


def worker_until(
    env: KEnv,
    done: Callable[[], bool],
    *,
    what: str,
    kinds: dict | None = None,
    timeout: float = WAIT_S,
) -> None:
    """Run the worker loop on a thread until `done()` holds, then stop it and join it (a
    condition wait, I1 plan choice 5). Fails naming `what` when `timeout` passes first, when
    the loop ends on its own before `done()` holds, or when the loop raises."""
    stop = threading.Event()
    errors: list[BaseException] = []

    def loop() -> None:
        try:
            worker_run(env, kinds, idle_exit_s=None, stop=stop)
        except BaseException as exc:  # noqa: BLE001 - reported below
            errors.append(exc)

    thread = threading.Thread(target=loop, name="worker-loop")
    thread.start()
    try:
        wait_for(lambda: done() or not thread.is_alive(), timeout=timeout, what=what)
    finally:
        stop.set()
        thread.join(WAIT_S)
    assert not thread.is_alive(), "the worker loop did not stop"
    assert not errors, errors
    assert done(), f"the worker loop ended before {what}"


# --- migrations -----------------------------------------------------------------------------


def migrations_with_rebuild(base: Path) -> Path:
    """The shipped corpus scripts plus `0003_fts.sql`, which drops and recreates `chunk_fts`
    empty and declares `-- rebuilds: chunk_fts` (STO-255)."""
    from retrellysrag.storage import migrate

    package = Path(migrate.__file__).resolve().parent / "migrations" / "corpus"
    target = base / "corpus-scripts-0003"
    target.mkdir(parents=True, exist_ok=True)
    for script in sorted(package.glob("*.sql")):
        (target / script.name).write_bytes(script.read_bytes())
    (target / "0003_fts.sql").write_text(
        "-- additive: false\n-- rebuilds: chunk_fts\n"
        "DROP TABLE chunk_fts;\n" + rebuild_module.FTS_DDL.format(name="chunk_fts") + ";\n",
        encoding="utf-8",
    )
    return target


def use_scripts(monkeypatch: pytest.MonkeyPatch, scripts: Path) -> None:
    """Every `Migrator("corpus")` of this process reads `scripts` from now on."""
    from retrellysrag.storage import migrate

    real = migrate._default_dir
    monkeypatch.setattr(
        migrate, "_default_dir", lambda kind: scripts if kind == "corpus" else real(kind)
    )
